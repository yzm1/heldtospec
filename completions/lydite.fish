# fish completion for lydite

# Main commands
complete -c lydite -n "__fish_use_subcommand" -a "contract" -d "Manage data contracts"
complete -c lydite -n "__fish_use_subcommand" -a "create-plugin" -d "Create a new Lydite plugin project from template"
complete -c lydite -n "__fish_use_subcommand" -a "diff" -d "Compare two datasets"
complete -c lydite -n "__fish_use_subcommand" -a "doctor" -d "Diagnose environment and configuration issues."
complete -c lydite -n "__fish_use_subcommand" -a "export-dbt" -d "Export Lydite config to dbt schema.yml format"
complete -c lydite -n "__fish_use_subcommand" -a "generate" -d "Generate synthetic test data"
complete -c lydite -n "__fish_use_subcommand" -a "infer" -d "Infer schema and generate config from data"
complete -c lydite -n "__fish_use_subcommand" -a "init" -d "Interactive config scaffolding - create a new validation config"
complete -c lydite -n "__fish_use_subcommand" -a "lineage" -d "Lineage and impact analysis"
complete -c lydite -n "__fish_use_subcommand" -a "migrate" -d "Migrate configurations"
complete -c lydite -n "__fish_use_subcommand" -a "plugins" -d "List registered plugins (metrics, loaders, outputs, scopes)"
complete -c lydite -n "__fish_use_subcommand" -a "profile" -d "Profile a dataset"
complete -c lydite -n "__fish_use_subcommand" -a "watch" -d "Anomaly detection commands"

# Second-level commands
complete -c lydite -n "__fish_seen_subcommand_from contract; and not __fish_seen_subcommand_from docs init lint verify" -a "docs init lint verify"
complete -c lydite -n "__fish_seen_subcommand_from lineage; and not __fish_seen_subcommand_from deps impact show validate" -a "deps impact show validate"
complete -c lydite -n "__fish_seen_subcommand_from migrate; and not __fish_seen_subcommand_from config gx" -a "config gx"
complete -c lydite -n "__fish_seen_subcommand_from plugins; and not __fish_seen_subcommand_from entrypoints list" -a "entrypoints list"
complete -c lydite -n "__fish_seen_subcommand_from watch; and not __fish_seen_subcommand_from learn run status" -a "learn run status"

# Global options
complete -c lydite -s c -l config -d "Config file path" -r -F
complete -c lydite -l out -d "Output file path" -r -F
complete -c lydite -l format -d "Output format" -a "table markdown json csv parquet yaml junit"
complete -c lydite -l no-cache -d "Disable file caching"
complete -c lydite -l streaming -d "Enable streaming mode"
complete -c lydite -l sample -d "Sample data" -a "head tail random"
complete -c lydite -l help -d "Show help message"
complete -c lydite -l version -d "Show version"
