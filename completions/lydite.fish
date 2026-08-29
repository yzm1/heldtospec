# fish completion for lydite

# Main commands
complete -c lydite -n "__fish_use_subcommand" -a "run" -d "Run validation pipeline"
complete -c lydite -n "__fish_use_subcommand" -a "validate" -d "Validate data against config"
complete -c lydite -n "__fish_use_subcommand" -a "infer" -d "Infer validation config"
complete -c lydite -n "__fish_use_subcommand" -a "profile" -d "Profile dataset statistics"
complete -c lydite -n "__fish_use_subcommand" -a "diff" -d "Compare two datasets"
complete -c lydite -n "__fish_use_subcommand" -a "generate" -d "Generate synthetic test data"
complete -c lydite -n "__fish_use_subcommand" -a "lineage" -d "Analyze data lineage"
complete -c lydite -n "__fish_use_subcommand" -a "migrate" -d "Migrate configs"
complete -c lydite -n "__fish_use_subcommand" -a "contract" -d "Manage data contracts"
complete -c lydite -n "__fish_use_subcommand" -a "init" -d "Initialize new config"
complete -c lydite -n "__fish_use_subcommand" -a "watch" -d "Watch and rerun"
complete -c lydite -n "__fish_use_subcommand" -a "plugins" -d "List plugins"
complete -c lydite -n "__fish_use_subcommand" -a "create-plugin" -d "Create plugin template"

# Global options
complete -c lydite -s c -l config -d "Config file path" -r -F
complete -c lydite -l out -d "Output file path" -r -F
complete -c lydite -l format -d "Output format" -a "yaml json markdown csv parquet junit"
complete -c lydite -l no-cache -d "Disable file caching"
complete -c lydite -l streaming -d "Enable streaming mode"
complete -c lydite -l sample -d "Sample data" -a "head tail random"
complete -c lydite -l help -d "Show help message"
complete -c lydite -l version -d "Show version"
