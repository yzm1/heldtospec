# fish completion for heldtospec

# Main commands
complete -c heldtospec -n "__fish_use_subcommand" -a "contract" -d "Manage data contracts"
complete -c heldtospec -n "__fish_use_subcommand" -a "create-plugin" -d "Create a new HeldToSpec plugin project from template"
complete -c heldtospec -n "__fish_use_subcommand" -a "diff" -d "Compare two datasets"
complete -c heldtospec -n "__fish_use_subcommand" -a "doctor" -d "Diagnose environment and configuration issues."
complete -c heldtospec -n "__fish_use_subcommand" -a "export-dbt" -d "Export HeldToSpec config to dbt schema.yml format"
complete -c heldtospec -n "__fish_use_subcommand" -a "generate" -d "Generate synthetic test data"
complete -c heldtospec -n "__fish_use_subcommand" -a "infer" -d "Infer schema and generate config from data"
complete -c heldtospec -n "__fish_use_subcommand" -a "init" -d "Interactive config scaffolding - create a new validation config"
complete -c heldtospec -n "__fish_use_subcommand" -a "lineage" -d "Lineage and impact analysis"
complete -c heldtospec -n "__fish_use_subcommand" -a "migrate" -d "Migrate configurations"
complete -c heldtospec -n "__fish_use_subcommand" -a "plugins" -d "List registered plugins (metrics, loaders, outputs, scopes)"
complete -c heldtospec -n "__fish_use_subcommand" -a "profile" -d "Profile a dataset"
complete -c heldtospec -n "__fish_use_subcommand" -a "watch" -d "Anomaly detection commands"

# Second-level commands
complete -c heldtospec -n "__fish_seen_subcommand_from contract; and not __fish_seen_subcommand_from docs init lint prove verify" -a "docs init lint prove verify"
complete -c heldtospec -n "__fish_seen_subcommand_from lineage; and not __fish_seen_subcommand_from deps impact show validate" -a "deps impact show validate"
complete -c heldtospec -n "__fish_seen_subcommand_from migrate; and not __fish_seen_subcommand_from config gx" -a "config gx"
complete -c heldtospec -n "__fish_seen_subcommand_from plugins; and not __fish_seen_subcommand_from entrypoints list" -a "entrypoints list"
complete -c heldtospec -n "__fish_seen_subcommand_from watch; and not __fish_seen_subcommand_from learn run status" -a "learn run status"

# Global options
complete -c heldtospec -s c -l config -d "Config file path" -r -F
complete -c heldtospec -l out -d "Output file path" -r -F
complete -c heldtospec -l format -d "Output format" -a "table markdown json csv parquet yaml junit"
complete -c heldtospec -l no-cache -d "Disable file caching"
complete -c heldtospec -l streaming -d "Enable streaming mode"
complete -c heldtospec -l sample -d "Sample data" -a "head tail random"
complete -c heldtospec -l help -d "Show help message"
complete -c heldtospec -l version -d "Show version"
