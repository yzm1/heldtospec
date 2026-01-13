# Shell Completion Scripts

This directory contains shell completion scripts for the Quivra CLI.

## Installation

### Automatic (Recommended)

```bash
quivra --install-completion
```

This will automatically detect your shell and install the completion script to the appropriate location.

### Manual Installation

#### Bash

```bash
# Copy to bash completion directory
sudo cp quivra.bash /usr/share/bash-completion/completions/quivra

# Or for user-only installation
mkdir -p ~/.local/share/bash-completion/completions
cp quivra.bash ~/.local/share/bash-completion/completions/quivra

# Reload
source ~/.bashrc
```

#### Zsh

```bash
# Copy to zsh completion directory
mkdir -p ~/.zsh/completions
cp _quivra ~/.zsh/completions/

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
cp quivra.fish ~/.config/fish/completions/

# Fish will automatically load completions
```

## Features

These completion scripts provide:

- **Command completion**: All quivra subcommands (run, validate, profile, diff, etc.)
- **Option completion**: Common flags like --config, --format, --out
- **File completion**: Automatic .yaml/.yml file completion for --config
- **Format completion**: Available output formats for --format

## Updating

When new commands or options are added to Quivra, regenerate these scripts:

```bash
# From the repository root
python -c "from quivra.cli.completion import BASH_COMPLETION; print(BASH_COMPLETION)" > completions/quivra.bash
python -c "from quivra.cli.completion import ZSH_COMPLETION; print(ZSH_COMPLETION)" > completions/_quivra
python -c "from quivra.cli.completion import FISH_COMPLETION; print(FISH_COMPLETION)" > completions/quivra.fish
```

Or use the built-in command:

```bash
quivra --show-completion > completions/quivra.<shell>
```

## Troubleshooting

See the [CLI Documentation](../docs/CLI.md#shell-completion) for detailed troubleshooting steps.
