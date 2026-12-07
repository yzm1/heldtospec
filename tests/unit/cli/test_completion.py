"""Shell completion must match the CLI it completes, and must not eat files.

The three completion scripts each hardcoded the subcommand list, and all three
had drifted: they offered `run` and `validate`, which are not subcommands and
exit 2, and omitted `doctor` and `export-dbt`, which are real. The list is now
read from the parser, so it cannot drift again.

Separately, `--install-completion` fell back to `~/.bash_completion` when no
completion directory existed and called `write_text()` on it - silently
discarding whatever the user already had in their own file.
"""

import argparse
import pathlib
import shutil
import subprocess
import sys

import pytest

from heldtospec.cli import completion
from heldtospec.cli.parser import create_parser

NOT_ON_WINDOWS = pytest.mark.skipif(
    sys.platform == "win32",
    reason="bash on Windows is Git Bash or WSL; the scripts and the shell "
    "semantics are checked on Linux and macOS",
)

SHELLS = ["bash", "zsh", "fish"]


def _real_subcommands() -> set[str]:
    names: set[str] = set()
    for action in create_parser()._actions:
        choices = getattr(action, "choices", None)
        if choices and hasattr(choices, "keys"):
            names |= set(choices.keys())
    return names


def _real_nested_subcommands() -> dict[str, set[str]]:
    nested: dict[str, set[str]] = {}
    for action in create_parser()._actions:
        choices = getattr(action, "choices", None)
        if not choices or not hasattr(choices, "items"):
            continue
        for parent, subparser in choices.items():
            children = {
                child
                for child_action in subparser._actions
                if isinstance(child_action, argparse._SubParsersAction)
                for child in child_action.choices
            }
            if children:
                nested[parent] = children
    return nested


class TestCommandsMatchTheParser:
    def test_the_helper_finds_the_real_commands(self):
        """Guards the tests below - an empty list would make them vacuous."""
        found = {name for name, _ in completion._subcommands()}
        assert found == _real_subcommands()
        assert len(found) > 5, f"suspiciously few commands: {found}"

    @pytest.mark.parametrize("shell", SHELLS)
    def test_every_real_command_is_offered(self, shell):
        script = completion.get_completion_script(shell)
        missing = [c for c in _real_subcommands() if c not in script]
        assert not missing, f"{shell} completion omits real commands: {missing}"

    @pytest.mark.parametrize("shell", SHELLS)
    def test_removed_commands_are_not_offered(self, shell):
        """`run` and `validate` are not subcommands; both exit 2."""
        script = completion.get_completion_script(shell)
        for gone in ("run", "validate"):
            assert f'"{gone}"' not in script and f"'{gone}:" not in script, (
                f"{shell} completion still offers `{gone}`"
            )

    @pytest.mark.parametrize("shell", SHELLS)
    def test_no_placeholder_is_left_unfilled(self, shell):
        script = completion.get_completion_script(shell)
        for placeholder in (
            "{commands}",
            "{zsh_commands}",
            "{bash_nested_cases}",
            "{zsh_nested_cases}",
            "{fish_commands}",
            "{fish_nested_commands}",
        ):
            assert placeholder not in script

    def test_nested_command_helper_matches_the_parser(self):
        assert {
            parent: set(children)
            for parent, children in completion._nested_subcommands().items()
        } == _real_nested_subcommands()

    @pytest.mark.parametrize("shell", SHELLS)
    def test_every_nested_command_is_offered(self, shell):
        script = completion.get_completion_script(shell)
        for parent, children in _real_nested_subcommands().items():
            assert parent in script
            for child in children:
                assert child in script

    @NOT_ON_WINDOWS
    def test_bash_completes_contract_children(self, tmp_path):
        if shutil.which("bash") is None:
            pytest.skip("bash not installed")
        path = tmp_path / "q.bash"
        path.write_text(completion.get_completion_script("bash"), encoding="utf-8")
        # `enable -n mapfile` stands in for bash 3.2, which macOS still ships
        # and which has no mapfile: a script using it completed nothing there.
        command = (
            "enable -n mapfile readarray; "
            f'source "{path}"; COMP_WORDS=(heldtospec contract ""); COMP_CWORD=2; '
            '_heldtospec_completion; printf "%s\\n" "${COMPREPLY[@]}"'
        )
        result = subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, timeout=60
        )
        assert result.returncode == 0, result.stderr
        assert set(result.stdout.splitlines()) == _real_nested_subcommands()["contract"]

    def test_format_choices_match_the_parser(self):
        """These matched already; asserted so they stay matched."""
        real = set()
        for action in create_parser()._actions:
            if "--format" in (action.option_strings or []) and action.choices:
                real = set(action.choices)
        assert real, "parser has no --format choices"
        script = completion.get_completion_script("bash")
        for fmt in real:
            assert fmt in script


class TestGeneratedScriptsAreValid:
    @NOT_ON_WINDOWS
    @pytest.mark.parametrize("shell", ["bash", "zsh"])
    def test_syntax(self, shell, tmp_path):
        """A stray quote in a subcommand's help would break the whole script."""
        if shutil.which(shell) is None:
            pytest.skip(f"{shell} not installed")
        path = tmp_path / f"q.{shell}"
        path.write_text(completion.get_completion_script(shell), encoding="utf-8")
        result = subprocess.run(
            [shell, "-n", str(path)], capture_output=True, text=True, timeout=60
        )
        assert result.returncode == 0, result.stderr

    def test_unsupported_shell_raises(self):
        with pytest.raises(ValueError, match="Unsupported shell"):
            completion.get_completion_script("powershell")


class TestInstallDoesNotDestroyUserFiles:
    @pytest.fixture
    def fake_home(self, tmp_path, monkeypatch):
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: home))

        real_exists = pathlib.Path.exists

        def no_completion_dirs(self):
            if str(self) in (
                "/etc/bash_completion.d",
                str(home / ".bash_completion.d"),
            ):
                return False
            return real_exists(self)

        monkeypatch.setattr(pathlib.Path, "exists", no_completion_dirs)
        return home

    def test_existing_bash_completion_content_is_kept(self, fake_home, capsys):
        target = fake_home / ".bash_completion"
        target.write_text("# mine\ncomplete -F _mytool mytool\n", encoding="utf-8")

        assert completion.install_completion("bash") == 0

        after = target.read_text(encoding="utf-8")
        assert "_mytool" in after, "the user's own completions were destroyed"
        assert "_heldtospec_completion" in after

    def test_reinstalling_replaces_rather_than_appends(self, fake_home):
        target = fake_home / ".bash_completion"
        target.write_text("# mine\n", encoding="utf-8")

        completion.install_completion("bash")
        completion.install_completion("bash")
        completion.install_completion("bash")

        after = target.read_text(encoding="utf-8")
        assert after.count("_heldtospec_completion()") == 1, (
            "block duplicated on re-install"
        )
        assert "# mine" in after

    def test_installing_into_an_empty_home_works(self, fake_home):
        target = fake_home / ".bash_completion"
        assert not target.exists()
        assert completion.install_completion("bash") == 0
        assert "_heldtospec_completion" in target.read_text(encoding="utf-8")

    def test_a_heldtospec_owned_file_is_written_whole(self, tmp_path):
        """No markers when the file belongs to heldtospec alone."""
        target = tmp_path / "completions" / "heldtospec.fish"
        completion._write_completion(target, "SCRIPT")
        assert target.read_text(encoding="utf-8") == "SCRIPT"


class TestGetInstallPathIsPure:
    @pytest.mark.parametrize("shell", ["zsh", "fish"])
    def test_it_does_not_create_directories(self, shell, tmp_path, monkeypatch):
        """A `get_*` function should not touch the filesystem."""
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: home))
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

        path = completion.get_install_path(shell)
        assert not path.parent.exists(), (
            f"get_install_path({shell!r}) created {path.parent}"
        )

    def test_unsupported_shell_raises(self):
        with pytest.raises(ValueError, match="Unsupported shell"):
            completion.get_install_path("powershell")


def test_the_dead_registrar_is_gone():
    """It was never called, and calling it raised ArgumentError on the real parser."""
    assert not hasattr(completion, "register_completion_commands")


def test_the_shell_list_matches_what_the_generator_supports():
    """`SHELLS` is written out by hand. The authority is the `templates` mapping
    inside `get_completion_script`, which raises for anything not in it - so a
    fourth shell added there would have its script generated but never tested.

    That mapping is a local variable, so it cannot be imported; it is read from
    the source with the AST rather than a regex, and the assertions below fail
    loudly if the shape it expects is no longer there. A derivation that
    silently finds nothing is worse than no derivation at all.
    """
    import ast
    import inspect

    from heldtospec.cli import completion

    tree = ast.parse(inspect.getsource(completion))
    function = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "get_completion_script"
        ),
        None,
    )
    assert function is not None, "get_completion_script has moved or been renamed"

    mapping = next(
        (
            node.value
            for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "templates" for t in node.targets
            )
            and isinstance(node.value, ast.Dict)
        ),
        None,
    )
    assert mapping is not None, (
        "the `templates` dict inside get_completion_script is gone; this guard "
        "is no longer reading the shell list"
    )

    supported = {
        key.value
        for key in mapping.keys
        if isinstance(key, ast.Constant) and isinstance(key.value, str)
    }
    assert supported, "no shell names read from the templates mapping"
    assert supported == set(SHELLS), {
        "generated but untested": sorted(supported - set(SHELLS)),
        "tested but not generated": sorted(set(SHELLS) - supported),
    }
