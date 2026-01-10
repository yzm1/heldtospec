from pathlib import Path

path = Path("/workspaces/quivra/src/quivra/cli/output.py")
content = path.read_text()

# Add import
import_line = "from ..output.processing import results_to_dataframe"
if import_line not in content:
    # Insert after existing imports
    if "from ..registry import MetricMetadata, get_all_metadata" in content:
        content = content.replace(
            "from ..registry import MetricMetadata, get_all_metadata",
            "from ..output.processing import results_to_dataframe\nfrom ..registry import MetricMetadata, get_all_metadata",
        )

# Remove definition of results_to_dataframe and _serialize_value
lines = content.splitlines()
new_lines = []
skip = False
for line in lines:
    if line.startswith(
        "def results_to_dataframe(results: list[dict[str, Any]]) -> pl.DataFrame:"
    ) or line.startswith("def _serialize_value(value: Any, metric_name: str) -> Any:"):
        skip = True
    elif (
        skip
        and line.startswith("def output_results(")
        or skip
        and line.startswith("class OutputFormat")
    ):  # Start of next function
        skip = False
        new_lines.append(line)
    elif skip:
        continue
    else:
        new_lines.append(line)

path.write_text("\n".join(new_lines))
print("Updated cli/output.py")
