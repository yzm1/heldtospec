"""Every GitHub link we ship must lead to this project.

The rename from the old name to HeldToSpec rewrote URLs mechanically, and one
became `https://github.com/heldtospec/heldtospec` - correct-looking, wrong owner. It
was the header of every config `heldtospec init` scaffolds, so each new user was
sent to a repository that is not this one. `github.com/heldtospec` is a real
organisation holding a different tool, which makes a wrong link worse than a
dead one: it resolves, and to someone else's product.

The canonical URL is read from `[project.urls] Repository` rather than written
out here, so the next rename moves both together instead of leaving this test
asserting a stale name.
"""

import pathlib
import re
import subprocess

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: Third-party projects we legitimately cite: pre-commit hooks, tools we
#: compare against, benchmark sources, and a sibling project of the maintainer.
EXTERNAL = {
    "github.com/David-OConnor/pyflow",
    "github.com/astral-sh/ruff-pre-commit",
    "github.com/github/gitignore",
    "github.com/gitleaks/gitleaks",
    "github.com/gunnarmorling/1brc",
    "github.com/ifnesi/1brc",
    "github.com/pdm-project/pdm",
    # `.vale.ini` downloads the Google style package from its release assets;
    # `test_quality_workflows.py` asserts that exact line, so the link is
    # required to be here, not merely tolerated.
    "github.com/vale-cli/Google",
    "github.com/yzm1/boundver",
}

#: The plugin scaffold ships a pyproject for the *user* to fill in; `yourorg`
#: is the placeholder they replace, not a link we are claiming.
PLACEHOLDERS = {"github.com/yourorg/heldtospec-example-plugin"}

URL = re.compile(r"github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


# audit-sweep-exempt: this file names the very string it forbids.
#
# A sweep that forbids a token has to contain it, and so does any test
# documenting the mistake. Such a file marks itself with the token below, so
# the exemption travels with the file and its reason rather than accumulating
# in a list somewhere else. Both sweeps in this repository passed until they
# were committed: `git grep` searches tracked files, so neither could see its
# own source until it was one.
SELF_EXEMPT = "audit-sweep-exempt"


def _marks_itself_exempt(relative_path: str) -> bool:
    try:
        return SELF_EXEMPT in (REPO_ROOT / relative_path).read_text(
            encoding="utf-8", errors="ignore"
        )
    except OSError:  # pragma: no cover - unreadable file
        return False


def _canonical() -> str:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    repository = data["project"]["urls"]["Repository"]
    return repository.split("://", 1)[-1].rstrip("/")


def _referenced() -> set[str]:
    listing = subprocess.run(
        ["git", "grep", "-lIE", URL.pattern],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    found: set[str] = set()
    for path in listing.stdout.split():
        if _marks_itself_exempt(path):
            continue
        text = (REPO_ROOT / path).read_text(encoding="utf-8", errors="ignore")
        found.update(m.removesuffix(".git") for m in URL.findall(text))
    return found


def test_the_canonical_url_is_declared():
    """Guard: everything below is measured against this, so it must be real."""
    canonical = _canonical()
    assert canonical.startswith("github.com/")
    assert canonical.count("/") == 2


def test_no_link_points_at_another_owners_repository():
    canonical = _canonical()
    allowed = EXTERNAL | PLACEHOLDERS | {canonical}
    stray = sorted(url for url in _referenced() if url not in allowed)
    assert stray == [], (
        "GitHub links that are neither this repository nor a known external "
        f"reference: {stray}"
    )


def test_the_sweep_actually_finds_links():
    """If `git grep` stops matching, the test above passes on an empty set."""
    assert _canonical() in _referenced()
    assert len(_referenced()) > 5


def test_every_allowance_is_still_used():
    """An allowance for a link that no longer exists hides its replacement."""
    referenced = _referenced()
    unused = sorted((EXTERNAL | PLACEHOLDERS) - referenced)
    assert unused == [], f"allow-listed but no longer referenced: {unused}"


def test_the_scaffolded_config_header_names_this_repository():
    """The instance that started this: `heldtospec init` writes a header comment."""
    source = (REPO_ROOT / "src" / "heldtospec" / "cli" / "init.py").read_text()
    header_urls = {url for url in URL.findall(source)}
    assert header_urls <= {_canonical()}, header_urls
