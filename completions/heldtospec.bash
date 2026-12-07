# bash completion for heldtospec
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
        _heldtospec_reply < <(compgen -W "contract create-plugin diff doctor export-dbt generate infer init lineage migrate plugins profile watch --help --version --install-completion --show-completion" -- "$cur")
        return 0
    fi

    # Complete second-level commands such as `contract verify`.
    if [[ ${COMP_CWORD} -eq 2 ]]; then
        case "${COMP_WORDS[1]}" in
            contract) _heldtospec_reply < <(compgen -W "docs init lint prove verify" -- "$cur"); return 0 ;;
            lineage) _heldtospec_reply < <(compgen -W "deps impact show validate" -- "$cur"); return 0 ;;
            migrate) _heldtospec_reply < <(compgen -W "config gx" -- "$cur"); return 0 ;;
            plugins) _heldtospec_reply < <(compgen -W "entrypoints list" -- "$cur"); return 0 ;;
            watch) _heldtospec_reply < <(compgen -W "learn run status" -- "$cur"); return 0 ;;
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
        _heldtospec_reply < <(compgen -W "table markdown json csv parquet yaml junit" -- "$cur")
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
