# bash completion for quivra
_quivra_completion() {
    local IFS=$'\n'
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

