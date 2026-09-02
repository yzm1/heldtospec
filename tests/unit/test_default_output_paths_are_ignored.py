"""Running HeldToSpec's own documented commands in a checkout must leave git clean.

`heldtospec init` writes `heldtospec.yaml` and `heldtospec generate` writes
`generated_data/` - both are the documented defaults, and neither was in
`.gitignore`. A contributor following the quickstart or `docs/TEST_DATA.md`
inside the repository ended up with untracked files that git offered to commit.

`my_config.yaml` was already ignored, which is the tell: the list covered an
older default and was never extended when the defaults moved.

The defaults are read from the code and the docs rather than repeated here, so
a default that changes is caught instead of leaving this test guarding a path
nothing writes any more.
"""

import pathlib
import re
import subprocess

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _is_ignored(relative_path: str) -> bool:
    """`git check-ignore` needs a concrete path for a directory-only pattern."""
    return (
        subprocess.run(
            ["git", "check-ignore", "-q", relative_path],
            cwd=REPO_ROOT,
            capture_output=True,
        ).returncode
        == 0
    )


def test_the_generate_default_is_ignored():
    source = (REPO_ROOT / "src/heldtospec/cli/generate.py").read_text()
    match = re.search(r'Path\("([a-z_]+)"\)', source)
    assert match, "could not find `heldtospec generate`'s default output directory"
    default = match.group(1)

    assert _is_ignored(f"{default}/anything.parquet"), (
        f"`heldtospec generate` writes {default}/ by default and .gitignore does "
        f"not cover it"
    )


def test_the_init_default_is_ignored():
    source = (REPO_ROOT / "src/heldtospec/cli/init.py").read_text()
    match = re.search(r'default="([a-z_]+\.yaml)"', source)
    assert match, "could not find `heldtospec init`'s default output file"

    assert _is_ignored(match.group(1)), (
        f"`heldtospec init` writes {match.group(1)} by default and .gitignore does "
        f"not cover it"
    )


def test_the_scaffolded_output_path_is_ignored():
    """`heldtospec init` scaffolds an `outputs:` block, and running it writes there.

    The comprehensive template configures `results.json`. `heldtospec.yaml` --
    what init itself writes -- was already covered; the file the generated
    config goes on to produce was not, so a user who followed the scaffold's
    own instructions ended up with an untracked file.
    """
    source = (REPO_ROOT / "src/heldtospec/cli/init.py").read_text()
    match = re.search(r'"outputs": \[\{"type": "json", "path": "([^"]+)"\}\]', source)
    assert match, "could not find the scaffolded output path"

    assert _is_ignored(match.group(1)), (
        f"`heldtospec init` scaffolds an output at {match.group(1)} and .gitignore "
        f"does not cover it"
    )


def test_the_profile_dump_is_ignored():
    """`--profile-execution` writes a ~200KB .prof into the current directory.

    Profiling from a checkout left a binary in the working tree that git
    offered to commit, which is the same fault as the two cases above.
    """
    source = (REPO_ROOT / "src/heldtospec/cli/main.py").read_text()
    match = re.search(r'f"(heldtospec_profile_)\{[^}]+\}(\.prof)"', source)
    assert match, "could not find the --profile-execution dump filename"
    written = f"{match.group(1)}1700000000{match.group(2)}"

    assert _is_ignored(written), (
        f"`--profile-execution` writes {written} and .gitignore does not cover it"
    )


@pytest.mark.parametrize("artifact", ["site", "dist", "build", "htmlcov"])
def test_documented_build_artifacts_are_ignored(artifact):
    """The commands CONTRIBUTING lists must not dirty the tree either."""
    assert _is_ignored(f"{artifact}/anything"), f"{artifact}/ is not ignored"


def test_check_ignore_reports_negatively_too():
    """Guard: if `git check-ignore` always said yes, every case above passes."""
    assert not _is_ignored("src/heldtospec/__init__.py")
