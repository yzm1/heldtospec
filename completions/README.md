# Shell completion scripts

This directory contains shell completion scripts for the HeldToSpec CLI.

## Installation

### Automatic (recommended)

```bash
heldtospec --install-completion
```

This will automatically detect your shell and install the completion script to the appropriate location.

### Manual installation

#### Bash

```bash
# Copy to bash completion directory
sudo cp heldtospec.bash /usr/share/bash-completion/completions/heldtospec

# Or for user-only installation
mkdir -p ~/.local/share/bash-completion/completions
cp heldtospec.bash ~/.local/share/bash-completion/completions/heldtospec

# Reload
source ~/.bashrc
```

#### Zsh

```bash
# Copy to zsh completion directory
mkdir -p ~/.zsh/completions
cp _heldtospec ~/.zsh/completions/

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
cp heldtospec.fish ~/.config/fish/completions/

# Fish will automatically load completions
```

## Features

These completion scripts provide:

- **Command completion**: All heldtospec subcommands (init, contract, profile, diff, etc.)
- **Option completion**: Common flags like --config, --format, --out
- **File completion**: Automatic .yaml/.yml file completion for --config
- **Format completion**: Available output formats for --format

## Updating

When new commands or options are added to HeldToSpec, regenerate these scripts:

```bash
# From the repository root
python -c "from heldtospec.cli.completion import BASH_COMPLETION; print(BASH_COMPLETION)" > completions/heldtospec.bash
python -c "from heldtospec.cli.completion import ZSH_COMPLETION; print(ZSH_COMPLETION)" > completions/_heldtospec
python -c "from heldtospec.cli.completion import FISH_COMPLETION; print(FISH_COMPLETION)" > completions/heldtospec.fish
```

Or use the built-in command:

```bash
heldtospec --show-completion > completions/heldtospec.<shell>
```

## Troubleshooting

See the [CLI Documentation](../docs/CLI.md#shell-completion) for detailed troubleshooting steps.
