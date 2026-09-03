"""The advisory prose report should remain deterministic and useful."""

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "check_prose.py"
SPEC = importlib.util.spec_from_file_location("check_prose", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
CHECK_PROSE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CHECK_PROSE
SPEC.loader.exec_module(CHECK_PROSE)

_prose = CHECK_PROSE._prose
discover = CHECK_PROSE.discover
measure = CHECK_PROSE.measure
render = CHECK_PROSE.render
DEFAULT_EXCLUDES = CHECK_PROSE.DEFAULT_EXCLUDES
DEFAULT_PATHS = CHECK_PROSE.DEFAULT_PATHS


def test_prose_extraction_ignores_code_tables_and_link_targets(tmp_path: Path):
    page = tmp_path / "page.md"
    page.write_text(
        "# A heading\n\n"
        "Use [the guide](https://example.com) now.\n\n"
        "| Hidden table sentence. |\n"
        "```python\nwas generated and complicated\n```\n",
        encoding="utf-8",
    )

    prose = _prose(page.read_text(encoding="utf-8"))

    assert "the guide" in prose
    assert "example.com" not in prose
    assert "Hidden table" not in prose
    assert "generated" not in prose


def test_report_ranks_pages_by_passive_rate(tmp_path: Path):
    active = tmp_path / "active.md"
    passive = tmp_path / "passive.md"
    active.write_text("You run the check. You read the result.\n", encoding="utf-8")
    passive.write_text("The result was generated. You read it.\n", encoding="utf-8")

    report = render([measure(active), measure(passive)])

    assert report.index("passive.md") < report.index("active.md")


def test_discovery_applies_explicit_exclusions():
    pages = discover(
        [Path("README.md"), Path("docs")],
        ("docs/ADR/", "docs/api/", "docs/CLI.md", "docs/CONFIG_REFERENCE.md"),
    )

    assert Path("README.md") in pages
    assert Path("docs/index.md") in pages
    assert not any(path.as_posix().startswith("docs/ADR/") for path in pages)
    assert Path("docs/CLI.md") not in pages


def test_default_report_covers_every_public_documentation_surface():
    pages = set(discover(list(DEFAULT_PATHS), DEFAULT_EXCLUDES))

    expected = set(Path(".").glob("*.md"))
    for directory in (
        ".github",
        "docs",
        "examples",
        "packages",
        "benchmarks",
        "completions",
        "src",
        "tests",
    ):
        expected.update(Path(directory).rglob("*.md"))
    expected.add(Path("docs/llms.txt"))

    assert expected <= pages, (
        f"documentation missing from prose report: {expected - pages}"
    )

    for page in (
        "README.md",
        "SECURITY.md",
        "SUPPORT.md",
        "docs/index.md",
        "examples/infer/README.md",
        "packages/heldtospec-ml/README.md",
        "benchmarks/README.md",
        "completions/README.md",
        ".github/pull_request_template.md",
        "docs/ADR/0032-current-project-scope.md",
        "docs/api/core.md",
        "docs/CLI.md",
        "docs/CONFIG_REFERENCE.md",
        "docs/TESTING_STRATEGY.md",
        "docs/llms.txt",
        "src/heldtospec/README.md",
        "tests/e2e/README.md",
    ):
        assert Path(page) in pages
