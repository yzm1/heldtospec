"""The completion scripts in `completions/` must be what the CLI generates.

`test_completion.py` checks the generator thoroughly -- every real command is
offered, removed commands are not, format choices match the parser. All of it
runs against freshly generated text. The three scripts committed under
`completions/`, which `completions/README.md` tells a user to install, were
never compared to it.

They had drifted in both directions. All three offered `run` and `validate`,
which are not subcommands -- validation is the root command and `--validate`
is a flag -- and none offered `doctor` or `export-dbt`, which are. A user who
installed them got tab-completion for two commands that error out and no
completion for two that work.

Regenerating is the fix, and this is the guard: the generator is already
correct, so the only thing that can rot is the copy on disk.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from heldtospec.cli.completion import get_completion_script

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = {"bash": "heldtospec.bash", "zsh": "_heldtospec", "fish": "heldtospec.fish"}


@pytest.mark.parametrize("shell,filename", sorted(SCRIPTS.items()))
def test_the_checked_in_script_is_what_the_generator_produces(
    shell: str, filename: str
):
    committed = (REPO_ROOT / "completions" / filename).read_text(encoding="utf-8")

    assert committed == get_completion_script(shell), (
        f"completions/{filename} is not what `heldtospec --show-completion "
        f"--completion-shell {shell}` produces. Regenerate it: that command, "
        "redirected over the file, is exactly how `completions/README.md` says "
        "to make it."
    )
