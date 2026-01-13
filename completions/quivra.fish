# fish completion for quivra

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

