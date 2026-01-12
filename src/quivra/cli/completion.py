"""Shell completion support for Quivra CLI.

Provides --install-completion and --show-completion commands
to enable tab completion in bash, zsh, and fish shells.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

# Bash completion script
BASH_COMPLETION = """# bash completion for quivra
_quivra_completion() {
    local IFS=$'\\n'
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"
    
    # Complete subcommands
    if [[ ${COMP_CWORD} -eq 1 ]]; then
        COMPREPLY=($(compgen -W "run validate infer profile diff generate lineage migrate contract init watch plugins create-plugin --help --version --install-completion --show-completion" -- "$cur"))
        return 0
    fi
    
    # Complete config files after -c or --config
    if [[ "$prev" == "-c" || "$prev" == "--config" ]]; then
        COMPREPLY=($(compgen -f -X '!*.yaml' -- "$cur"))
        COMPREPLY+=($(compgen -f -X '!*.yml' -- "$cur"))
        return 0
    fi
    
    # Complete output formats
    if [[ "$prev" == "--format" ]]; then
        COMPREPLY=($(compgen -W "yaml json markdown csv parquet junit" -- "$cur"))
        return 0
    fi
    
    # Complete file paths
    if [[ "$cur" == -* ]]; then
        COMPREPLY=($(compgen -W "--config --out --format --no-cache --streaming --sample --help" -- "$cur"))
    else
        COMPREPLY=($(compgen -f -- "$cur"))
    fi
}

complete -F _quivra_completion quivra
"""

# Zsh completion script
ZSH_COMPLETION = """#compdef quivra

_quivra() {
    local -a commands
    commands=(
        'run:Run validation pipeline'
        'validate:Validate data against config'
        'infer:Infer validation config from data'
        'profile:Profile dataset statistics'
        'diff:Compare two datasets'
        'generate:Generate synthetic test data'
        'lineage:Analyze data lineage'
        'migrate:Migrate configs from other tools'
        'contract:Manage data contracts'
        'init:Initialize new config interactively'
        'watch:Watch files and rerun validation'
        'plugins:List available plugins'
        'create-plugin:Create a new plugin template'
    )
    
    local -a options
    options=(
        '(-c --config)'{-c,--config}'[Config file path]:config:_files -g "*.yaml *.yml"'
        '--out[Output file path]:output:_files'
        '--format[Output format]:format:(yaml json markdown csv parquet junit)'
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
            _describe -t commands 'quivra commands' commands
            _describe -t options 'global options' options
            ;;
        args)
            case $words[1] in
                run|validate|infer|profile|diff|generate|lineage|migrate|contract|init|watch)
                    _arguments $options
                    ;;
            esac
            ;;
    esac
}

_quivra "$@"
"""

# Fish completion script
FISH_COMPLETION = """# fish completion for quivra

# Main commands
complete -c quivra -n "__fish_use_subcommand" -a "run" -d "Run validation pipeline"
complete -c quivra -n "__fish_use_subcommand" -a "validate" -d "Validate data against config"
complete -c quivra -n "__fish_use_subcommand" -a "infer" -d "Infer validation config"
complete -c quivra -n "__fish_use_subcommand" -a "profile" -d "Profile dataset statistics"
complete -c quivra -n "__fish_use_subcommand" -a "diff" -d "Compare two datasets"
complete -c quivra -n "__fish_use_subcommand" -a "generate" -d "Generate synthetic test data"
complete -c quivra -n "__fish_use_subcommand" -a "lineage" -d "Analyze data lineage"
complete -c quivra -n "__fish_use_subcommand" -a "migrate" -d "Migrate configs"
complete -c quivra -n "__fish_use_subcommand" -a "contract" -d "Manage data contracts"
complete -c quivra -n "__fish_use_subcommand" -a "init" -d "Initialize new config"
complete -c quivra -n "__fish_use_subcommand" -a "watch" -d "Watch and rerun"
complete -c quivra -n "__fish_use_subcommand" -a "plugins" -d "List plugins"
complete -c quivra -n "__fish_use_subcommand" -a "create-plugin" -d "Create plugin template"

# Global options
complete -c quivra -s c -l config -d "Config file path" -r -F
complete -c quivra -l out -d "Output file path" -r -F
complete -c quivra -l format -d "Output format" -a "yaml json markdown csv parquet junit"
complete -c quivra -l no-cache -d "Disable file caching"
complete -c quivra -l streaming -d "Enable streaming mode"
complete -c quivra -l sample -d "Sample data" -a "head tail random"
complete -c quivra -l help -d "Show help message"
complete -c quivra -l version -d "Show version"
"""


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
    if shell == "bash":
        return BASH_COMPLETION
    elif shell == "zsh":
        return ZSH_COMPLETION
    elif shell == "fish":
        return FISH_COMPLETION
    else:
        raise ValueError(f"Unsupported shell: {shell}")


def get_install_path(shell: str) -> Path:
    """Get the installation path for shell completion scripts."""
    home = Path.home()

    if shell == "bash":
        # Check for bash_completion.d directory
        if (Path("/etc/bash_completion.d")).exists():
            return Path("/etc/bash_completion.d/quivra")
        elif (home / ".bash_completion.d").exists():
            return home / ".bash_completion.d" / "quivra"
        else:
            return home / ".bash_completion"

    elif shell == "zsh":
        # Use XDG_DATA_HOME or fallback
        xdg_data = os.environ.get("XDG_DATA_HOME", str(home / ".local/share"))
        comp_dir = Path(xdg_data) / "zsh" / "site-functions"
        comp_dir.mkdir(parents=True, exist_ok=True)
        return comp_dir / "_quivra"

    elif shell == "fish":
        # Fish uses XDG_CONFIG_HOME
        xdg_config = os.environ.get("XDG_CONFIG_HOME", str(home / ".config"))
        comp_dir = Path(xdg_config) / "fish" / "completions"
        comp_dir.mkdir(parents=True, exist_ok=True)
        return comp_dir / "quivra.fish"

    raise ValueError(f"Unsupported shell: {shell}")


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
        print(script)
        return 0
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


def install_completion(shell: str | None = None) -> int:
    """Install shell completion for quivra."""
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

        # Create parent directory if needed
        install_path.parent.mkdir(parents=True, exist_ok=True)

        # Write completion script
        install_path.write_text(script)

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


def register_completion_commands(parser: argparse.ArgumentParser) -> None:
    """Add completion-related arguments to the parser."""
    parser.add_argument(
        "--install-completion",
        action="store_true",
        help="Install shell completion for the current shell",
    )
    parser.add_argument(
        "--show-completion",
        action="store_true",
        help="Show shell completion script",
    )
    parser.add_argument(
        "--completion-shell",
        choices=["bash", "zsh", "fish"],
        help="Specify shell for completion (auto-detected if not provided)",
    )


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
