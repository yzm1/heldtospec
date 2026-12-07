"""Shell completion support for HeldToSpec CLI.

Provides --install-completion and --show-completion commands
to enable tab completion in bash, zsh, and fish shells.
"""

import argparse
import os
import sys
from pathlib import Path

# Bash completion script
BASH_COMPLETION = """# bash completion for heldtospec
# Works in bash 3.2, which macOS still ships as /bin/bash: no `mapfile`.
_heldtospec_reply() {
    COMPREPLY=()
    local line
    while IFS= read -r line; do COMPREPLY+=("$line"); done
}

_heldtospec_completion() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"

    # Complete subcommands
    if [[ ${COMP_CWORD} -eq 1 ]]; then
        _heldtospec_reply < <(compgen -W "{commands} --help --version --install-completion --show-completion" -- "$cur")
        return 0
    fi

    # Complete second-level commands such as `contract verify`.
    if [[ ${COMP_CWORD} -eq 2 ]]; then
        case "${COMP_WORDS[1]}" in
{bash_nested_cases}
        esac
    fi

    # Complete config files after -c or --config
    if [[ "$prev" == "-c" || "$prev" == "--config" ]]; then
        _heldtospec_reply < <(
            compgen -f -X '!*.yaml' -- "$cur"
            compgen -f -X '!*.yml' -- "$cur"
        )
        return 0
    fi

    # Complete output formats
    if [[ "$prev" == "--format" ]]; then
        _heldtospec_reply < <(compgen -W "{formats}" -- "$cur")
        return 0
    fi

    # Complete file paths
    if [[ "$cur" == -* ]]; then
        _heldtospec_reply < <(compgen -W "--config --out --format --no-cache --streaming --sample --help" -- "$cur")
    else
        _heldtospec_reply < <(compgen -f -- "$cur")
    fi
}

complete -F _heldtospec_completion heldtospec
"""

# Zsh completion script
ZSH_COMPLETION = """#compdef heldtospec

_heldtospec() {
    local -a commands
    commands=(
{zsh_commands}
    )

    local -a options
    options=(
        '(-c --config)'{-c,--config}'[Config file path]:config:_files -g "*.yaml *.yml"'
        '--out[Output file path]:output:_files'
        '--format[Output format]:format:({formats})'
        '--no-cache[Disable file caching]'
        '--streaming[Enable streaming mode]'
        '--sample[Sample data]:strategy:(head tail random)'
        '--help[Show help message]'
        '--version[Show version]'
    )

    _arguments -C \\
        '1: :->command' \\
        '*:: :->args' && return 0

    case $state in
        command)
            _describe -t commands 'heldtospec commands' commands
            _describe -t options 'global options' options
            ;;
        args)
            case $words[1] in
{zsh_nested_cases}
                *)
                    _arguments $options
                    ;;
            esac
            ;;
    esac
}

_heldtospec "$@"
"""

# Fish completion script
FISH_COMPLETION = """# fish completion for heldtospec

# Main commands
{fish_commands}

# Second-level commands
{fish_nested_commands}

# Global options
complete -c heldtospec -s c -l config -d "Config file path" -r -F
complete -c heldtospec -l out -d "Output file path" -r -F
complete -c heldtospec -l format -d "Output format" -a "{formats}"
complete -c heldtospec -l no-cache -d "Disable file caching"
complete -c heldtospec -l streaming -d "Enable streaming mode"
complete -c heldtospec -l sample -d "Sample data" -a "head tail random"
complete -c heldtospec -l help -d "Show help message"
complete -c heldtospec -l version -d "Show version"
"""


def _subcommands() -> list[tuple[str, str]]:
    """The CLI's real subcommands, as (name, help), taken from the parser.

    The three completion scripts used to hardcode this list, and it had
    drifted: all three offered `run` and `validate`, which are not
    subcommands and exit 2, while omitting `doctor` and `export-dbt`, which
    are. Reading the parser means the list cannot drift again.
    """
    from .parser import create_parser  # local import: parser imports this package

    commands: dict[str, str] = {}
    for action in create_parser()._actions:
        choices = getattr(action, "choices", None)
        if not choices or not hasattr(choices, "items"):
            continue

        # argparse keeps each subcommand's `help=` on the subparsers action
        # rather than on the subparser, so prefer that and fall back to the
        # subparser's own description.
        help_by_name = {
            entry.metavar or entry.dest: (entry.help or "")
            for entry in getattr(action, "_choices_actions", [])
        }
        for name, subparser in choices.items():
            text = (
                help_by_name.get(name, "")
                or (getattr(subparser, "description", None) or "")
            ).strip()
            # One line, no quotes: these are interpolated into shell string
            # literals, and a stray quote would break the whole script.
            text = text.splitlines()[0] if text else f"{name} command"
            commands[name] = text.replace("'", "").replace('"', "")[:70]
    return sorted(commands.items())


def _nested_subcommands() -> dict[str, list[str]]:
    """Return the parser's second-level command names grouped by parent."""
    from .parser import create_parser

    nested: dict[str, list[str]] = {}
    for action in create_parser()._actions:
        choices = getattr(action, "choices", None)
        if not choices or not hasattr(choices, "items"):
            continue
        for parent, subparser in choices.items():
            children: set[str] = set()
            for child_action in subparser._actions:
                child_choices = getattr(child_action, "choices", None)
                if child_choices and hasattr(child_choices, "keys"):
                    children.update(child_choices.keys())
            if children:
                nested[parent] = sorted(children)
    return dict(sorted(nested.items()))


def _format_choices() -> list[str]:
    """The --format values the parser accepts.

    Hardcoded in all three scripts before; adding `table` to the parser made
    them disagree, which the drift test written for Finding 60 caught. Reading
    the parser closes that gap the same way the command list was closed.
    """
    from .parser import create_parser

    for action in create_parser()._actions:
        if "--format" in (action.option_strings or []) and action.choices:
            return list(action.choices)
    return []


def _fill(template: str, shell: str) -> str:
    """Substitute the command placeholders in a completion template.

    `str.replace` rather than `str.format`: the scripts are full of literal
    braces (`${COMP_WORDS[COMP_CWORD]}`, `{-c,--config}`) that would have to
    be escaped otherwise.
    """
    commands = _subcommands()
    names = [name for name, _ in commands]
    nested = _nested_subcommands()
    formats = " ".join(_format_choices())

    template = template.replace("{formats}", formats)

    if shell == "bash":
        cases = "\n".join(
            f'            {parent}) _heldtospec_reply < <(compgen -W "{" ".join(children)}" -- "$cur"); return 0 ;;'
            for parent, children in nested.items()
        )
        return template.replace("{commands}", " ".join(names)).replace(
            "{bash_nested_cases}", cases
        )
    if shell == "zsh":
        listing = "\n".join(
            f"        '{name}:{help_text}'" for name, help_text in commands
        )
        cases = "\n".join(
            f"                {parent})\n"
            f"                    _values '{parent} command' {' '.join(children)}\n"
            "                    ;;"
            for parent, children in nested.items()
        )
        return template.replace("{zsh_commands}", listing).replace(
            "{zsh_nested_cases}", cases
        )
    if shell == "fish":
        listing = "\n".join(
            f'complete -c heldtospec -n "__fish_use_subcommand" -a "{name}" '
            f'-d "{help_text}"'
            for name, help_text in commands
        )
        nested_listing = "\n".join(
            f'complete -c heldtospec -n "__fish_seen_subcommand_from {parent}; '
            f"and not __fish_seen_subcommand_from {' '.join(children)}" + '" '
            f'-a "{" ".join(children)}"'
            for parent, children in nested.items()
        )
        return template.replace("{fish_commands}", listing).replace(
            "{fish_nested_commands}", nested_listing
        )
    return template


def get_shell() -> str | None:
    """Detect the current shell."""
    shell = os.environ.get("SHELL", "")
    if "bash" in shell:
        return "bash"
    elif "zsh" in shell:
        return "zsh"
    elif "fish" in shell:
        return "fish"
    return None


def get_completion_script(shell: str) -> str:
    """Get the completion script for the specified shell."""
    templates = {
        "bash": BASH_COMPLETION,
        "zsh": ZSH_COMPLETION,
        "fish": FISH_COMPLETION,
    }
    if shell not in templates:
        raise ValueError(f"Unsupported shell: {shell}")
    return _fill(templates[shell], shell)


def get_install_path(shell: str) -> Path:
    """Get the installation path for shell completion scripts."""
    home = Path.home()

    if shell == "bash":
        # Check for bash_completion.d directory
        if (Path("/etc/bash_completion.d")).exists():
            return Path("/etc/bash_completion.d/heldtospec")
        elif (home / ".bash_completion.d").exists():
            return home / ".bash_completion.d" / "heldtospec"
        else:
            return home / ".bash_completion"

    elif shell == "zsh":
        # Use XDG_DATA_HOME or fallback. No mkdir here - a `get_*` function
        # that creates directories surprises anyone calling it just to show
        # the path. `install_completion` creates the parent when it writes.
        xdg_data = os.environ.get("XDG_DATA_HOME", str(home / ".local/share"))
        return Path(xdg_data) / "zsh" / "site-functions" / "_heldtospec"

    elif shell == "fish":
        # Fish uses XDG_CONFIG_HOME
        xdg_config = os.environ.get("XDG_CONFIG_HOME", str(home / ".config"))
        return Path(xdg_config) / "fish" / "completions" / "heldtospec.fish"

    raise ValueError(f"Unsupported shell: {shell}")


#: Markers delimiting heldtospec's block inside a file it does not own.
_BLOCK_START = "# >>> heldtospec completion >>>"
_BLOCK_END = "# <<< heldtospec completion <<<"


def _write_completion(install_path: Path, script: str) -> None:
    """Write the script, without destroying a file heldtospec does not own.

    `~/.bash_completion` is the user's own file and may already hold their
    completions; this used to `write_text()` straight over it, silently
    discarding whatever was there. Files that are heldtospec's alone (a
    `heldtospec`/`_heldtospec`/`heldtospec.fish` under a completions directory) are still
    written whole.

    In the shared case the script goes inside markers, and a re-install
    replaces that block rather than appending a second copy.
    """
    install_path.parent.mkdir(parents=True, exist_ok=True)

    owned_by_heldtospec = install_path.name in {
        "heldtospec",
        "_heldtospec",
        "heldtospec.fish",
    }
    if owned_by_heldtospec:
        install_path.write_text(script)
        return

    block = f"{_BLOCK_START}\n{script}\n{_BLOCK_END}\n"
    existing = install_path.read_text(encoding="utf-8") if install_path.exists() else ""

    if _BLOCK_START in existing and _BLOCK_END in existing:
        before, _, rest = existing.partition(_BLOCK_START)
        _, _, after = rest.partition(_BLOCK_END)
        install_path.write_text(before + block + after.lstrip("\n"), encoding="utf-8")
        return

    separator = "" if not existing or existing.endswith("\n") else "\n"
    install_path.write_text(existing + separator + block, encoding="utf-8")


def show_completion(shell: str | None = None) -> int:
    """Print the completion script for the specified shell."""
    if shell is None:
        shell = get_shell()

    if shell is None:
        print(
            "Error: Could not detect shell. Please specify with --shell",
            file=sys.stderr,
        )
        print("Supported shells: bash, zsh, fish", file=sys.stderr)
        return 1

    try:
        script = get_completion_script(shell)
        # The script already ends in a newline; `print` would add a second one,
        # so `--show-completion > file` and `--install-completion` -- which
        # writes the same string verbatim -- produced different bytes.
        sys.stdout.write(script)
        return 0
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def install_completion(shell: str | None = None) -> int:
    """Install shell completion for heldtospec."""
    if shell is None:
        shell = get_shell()

    if shell is None:
        print(
            "Error: Could not detect shell. Please specify with --shell",
            file=sys.stderr,
        )
        print("Supported shells: bash, zsh, fish", file=sys.stderr)
        return 1

    try:
        script = get_completion_script(shell)
        install_path = get_install_path(shell)
        _write_completion(install_path, script)

        print(f"✓ Completion script installed to: {install_path}")
        print()
        print("To enable completion, run:")
        print()

        if shell == "bash":
            if install_path.name == ".bash_completion":
                print(f"  source {install_path}")
            else:
                print("  # Reload your shell or run:")
                print(f"  source {install_path}")
            print()
            print("To make it permanent, add this to your ~/.bashrc:")
            print(f"  source {install_path}")

        elif shell == "zsh":
            print("  # Add this to your ~/.zshrc if not already present:")
            print(f"  fpath=({install_path.parent} $fpath)")
            print("  autoload -Uz compinit && compinit")
            print()
            print("  # Then reload your shell:")
            print("  exec zsh")

        elif shell == "fish":
            print("  # Completion should be available immediately.")
            print("  # If not, reload fish config:")
            print("  source ~/.config/fish/config.fish")

        return 0

    except Exception as e:
        print(f"Error installing completion: {e}", file=sys.stderr)
        return 1


# `register_completion_commands` used to live here. It was never called -
# `parser.py` declares --install-completion, --show-completion and
# --completion-shell inline - and calling it on the real parser raised
# `ArgumentError: argument --install-completion: conflicting option string`.
# Dead code that could only break its one plausible caller.


def handle_completion_commands(args: argparse.Namespace) -> int | None:
    """Handle completion commands if present.

    Returns:
        Exit code if a completion command was handled, None otherwise.
    """
    if hasattr(args, "install_completion") and args.install_completion:
        shell = getattr(args, "completion_shell", None)
        return install_completion(shell)

    if hasattr(args, "show_completion") and args.show_completion:
        shell = getattr(args, "completion_shell", None)
        return show_completion(shell)

    return None
