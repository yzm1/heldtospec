# Shell Completion Scripts

This directory contains shell completion scripts for the Lydite CLI.

## Installation

### Automatic (Recommended)

```bash
lydite --install-completion
```

This will automatically detect your shell and install the completion script to the appropriate location.

### Manual Installation

#### Bash

```bash
# Copy to bash completion directory
sudo cp lydite.bash /usr/share/bash-completion/completions/lydite

# Or for user-only installation
mkdir -p ~/.local/share/bash-completion/completions
cp lydite.bash ~/.local/share/bash-completion/completions/lydite

# Reload
source ~/.bashrc
```

#### Zsh

```bash
# Copy to zsh completion directory
mkdir -p ~/.zsh/completions
cp _lydite ~/.zsh/completions/

# Add to ~/.zshrc if not already present:
fpath=(~/.zsh/completions $fpath)
autoload -Uz compinit && compinit

# Reload
source ~/.zshrc
```

#### Fish

```bash
# Copy to fish completion directory
mkdir -p ~/.config/fish/completions
cp lydite.fish ~/.config/fish/completions/

# Fish will automatically load completions
```

## Features

These completion scripts provide:

- **Command completion**: All lydite subcommands (run, validate, profile, diff, etc.)
- **Option completion**: Common flags like --config, --format, --out
- **File completion**: Automatic .yaml/.yml file completion for --config
- **Format completion**: Available output formats for --format

## Updating

When new commands or options are added to Lydite, regenerate these scripts:

```bash
# From the repository root
python -c "from lydite.cli.completion import BASH_COMPLETION; print(BASH_COMPLETION)" > completions/lydite.bash
python -c "from lydite.cli.completion import ZSH_COMPLETION; print(ZSH_COMPLETION)" > completions/_lydite
python -c "from lydite.cli.completion import FISH_COMPLETION; print(FISH_COMPLETION)" > completions/lydite.fish
```

Or use the built-in command:

```bash
lydite --show-completion > completions/lydite.<shell>
```

## Troubleshooting

See the [CLI Documentation](../docs/CLI.md#shell-completion) for detailed troubleshooting steps.
