# bash completion for heldtospec
_heldtospec_completion() {
    local cur="${COMP_WORDS[COMP_CWORD]}"
    local prev="${COMP_WORDS[COMP_CWORD-1]}"

    # Complete subcommands
    if [[ ${COMP_CWORD} -eq 1 ]]; then
        mapfile -t COMPREPLY < <(compgen -W "contract create-plugin diff doctor export-dbt generate infer init lineage migrate plugins profile watch --help --version --install-completion --show-completion" -- "$cur")
        return 0
    fi

    # Complete second-level commands such as `contract verify`.
    if [[ ${COMP_CWORD} -eq 2 ]]; then
        case "${COMP_WORDS[1]}" in
            contract) mapfile -t COMPREPLY < <(compgen -W "docs init lint prove verify" -- "$cur"); return 0 ;;
            lineage) mapfile -t COMPREPLY < <(compgen -W "deps impact show validate" -- "$cur"); return 0 ;;
            migrate) mapfile -t COMPREPLY < <(compgen -W "config gx" -- "$cur"); return 0 ;;
            plugins) mapfile -t COMPREPLY < <(compgen -W "entrypoints list" -- "$cur"); return 0 ;;
            watch) mapfile -t COMPREPLY < <(compgen -W "learn run status" -- "$cur"); return 0 ;;
        esac
    fi

    # Complete config files after -c or --config
    if [[ "$prev" == "-c" || "$prev" == "--config" ]]; then
        mapfile -t COMPREPLY < <(
            compgen -f -X '!*.yaml' -- "$cur"
            compgen -f -X '!*.yml' -- "$cur"
        )
        return 0
    fi

    # Complete output formats
    if [[ "$prev" == "--format" ]]; then
        mapfile -t COMPREPLY < <(compgen -W "table markdown json csv parquet yaml junit" -- "$cur")
        return 0
    fi

    # Complete file paths
    if [[ "$cur" == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W "--config --out --format --no-cache --streaming --sample --help" -- "$cur")
    else
        mapfile -t COMPREPLY < <(compgen -f -- "$cur")
    fi
}

complete -F _heldtospec_completion heldtospec
