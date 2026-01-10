import sys
from pathlib import Path

path = Path("/workspaces/quivra/src/quivra/cli/main.py")
content = path.read_text()

# Fix 1: Add QuivraUserError import
old_import = "from .errors import format_config_error, format_data_error, print_error"
new_import = "from .errors import QuivraUserError, format_config_error, format_data_error, print_error"
if old_import in content:
    content = content.replace(old_import, new_import)

# Fix 2: Remove args.json and fix ExitCode.SUCCESS.value
content = content.replace(
    "print_available_metrics(args.json)", "print_available_metrics()"
)
content = content.replace("return ExitCode.SUCCESS.value", "return ExitCode.SUCCESS")

# Fix 3: print_error calls
# Case 1: ConfigError
content = content.replace(
    'print_error(f"Configuration Error: {e}")',
    "print_error(format_config_error(str(e)))",
)

# Case 2: Generic Exception in load_configs
content = content.replace(
    'print_error(f"Failed to load configuration: {e}")',
    'print_error(format_config_error(f"Failed to load configuration: {e}"))',
)

# Case 3: QuivraError in main loop
content = content.replace(
    "print_error(str(e))",
    'print_error(QuivraUserError(title="Runtime Error", message=str(e)))',
)

# Case 4: Unexpected error
content = content.replace(
    'print_error(f"Unexpected error: {e}")',
    'print_error(QuivraUserError(title="Unexpected Error", message=f"Unexpected error: {e}"))',
)

path.write_text(content)
print("Updated main.py")
