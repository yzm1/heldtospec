"""Regression checks for executable claims in current documentation."""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import re
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

from heldtospec.cli.parser import create_parser
from heldtospec.config import RootConfig
from heldtospec.errors import ConfigError
from heldtospec.scopes import get_scope

REPO_ROOT = Path(__file__).resolve().parents[2]


def _current_markdown_files() -> list[Path]:
    files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "benchmarks" / "README.md",
    ]
    for root in ("docs", "examples", "packages"):
        files.extend((REPO_ROOT / root).rglob("*.md"))

    return [path for path in files if "ADR" not in path.parts]


def _accepted_adr_files() -> list[Path]:
    accepted = []
    for path in sorted((REPO_ROOT / "docs" / "ADR").glob("*.md")):
        header = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        if re.search(r"\bStatus\b.*Accepted|^Accepted", header, flags=re.MULTILINE):
            accepted.append(path)
    return accepted


def _metric_input_shape_failures(config: RootConfig, label: str) -> list[str]:
    """Return documented metric/scope pairings the planner would reject."""
    import heldtospec.metrics  # noqa: F401
    from heldtospec.capabilities import MetricInputMode, ScopeCapability
    from heldtospec.config.utils import parse_metric_spec
    from heldtospec.registry import get_all_metadata

    metadata = get_all_metadata()
    failures = []
    for task in config.analysis_tasks:
        try:
            capabilities = get_scope(task.scope).provides_capabilities
        except ConfigError:
            # A documentation block may define a custom scope earlier in the
            # tutorial without importing it into this test process.
            continue
        for spec in task.default_metrics:
            name, _parameters = parse_metric_spec(spec)
            if name not in metadata:
                continue
            mode = metadata[name].input_mode
            if mode is MetricInputMode.COLUMN and (
                ScopeCapability.ITERATES_OVER_COLUMNS not in capabilities
            ):
                failures.append(
                    f"{label}: task {task.name!r} uses column metric {name!r} "
                    f"with aggregate scope {task.scope!r}"
                )
            elif mode is MetricInputMode.PREDICTOR_TARGET and (
                ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR not in capabilities
            ):
                failures.append(
                    f"{label}: task {task.name!r} uses predictor/target metric "
                    f"{name!r} with scope {task.scope!r}"
                )
            elif mode is MetricInputMode.SLICE and (
                ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR in capabilities
            ):
                failures.append(
                    f"{label}: task {task.name!r} uses slice metric {name!r} "
                    f"with predictor/target scope {task.scope!r}"
                )

        for rule in task.column_metrics:
            for spec in rule.metrics:
                name, _parameters = parse_metric_spec(spec)
                if (
                    name in metadata
                    and metadata[name].input_mode is not MetricInputMode.COLUMN
                ):
                    failures.append(
                        f"{label}: task {task.name!r} puts non-column metric "
                        f"{name!r} in a column_metrics rule"
                    )
    return failures


def test_documented_metric_inventory_matches_core_registry() -> None:
    """The quick-reference table must track every registered core name."""
    code = """
import json
import heldtospec.metrics
from heldtospec.registry import get_all_metadata
print('__HELDTOSPEC_METRICS__' + json.dumps(sorted(get_all_metadata())))
"""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = next(
        line.removeprefix("__HELDTOSPEC_METRICS__")
        for line in completed.stdout.splitlines()
        if line.startswith("__HELDTOSPEC_METRICS__")
    )
    registered = set(json.loads(payload))

    text = (REPO_ROOT / "docs" / "METRICS.md").read_text(encoding="utf-8")
    table = text.split("### All metrics (alphabetical)", 1)[1].split("\n---", 1)[0]
    documented = set(re.findall(r"^\| `([^`]+)` \|", table, flags=re.MULTILINE))

    assert documented == registered
    assert f"includes {len(registered)} registered core metric names" in text


def test_documented_metric_input_shapes_match_core_registry() -> None:
    """The dispatch guide must track every non-default metric input shape."""
    code = """
import json
import heldtospec.metrics
from heldtospec.registry import get_all_metadata
print('__HELDTOSPEC_INPUTS__' + json.dumps({
    name: item.input_mode.value for name, item in get_all_metadata().items()
}))
"""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    payload = next(
        line.removeprefix("__HELDTOSPEC_INPUTS__")
        for line in completed.stdout.splitlines()
        if line.startswith("__HELDTOSPEC_INPUTS__")
    )
    input_modes = json.loads(payload)

    text = (REPO_ROOT / "docs" / "METRICS.md").read_text(encoding="utf-8")
    slice_section = text.split("- **Slice:**", 1)[1].split(
        "- **Predictor/target:**", 1
    )[0]
    documented_slice = set(re.findall(r"`([^`]+)`", slice_section))
    documented_predictor = set(
        re.findall(r"- \*\*Predictor/target:\*\* `([^`]+)`", text)
    )

    expected_slice = {
        name for name, input_mode in input_modes.items() if input_mode == "slice"
    }
    expected_predictor = {
        name
        for name, input_mode in input_modes.items()
        if input_mode == "predictor_target"
    }

    assert documented_slice == expected_slice
    assert documented_predictor == expected_predictor


def test_cli_reference_lists_every_root_option_and_subcommand() -> None:
    parser = create_parser()
    cli_text = (REPO_ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")

    long_options = {
        option
        for action in parser._actions
        for option in action.option_strings
        if option.startswith("--") and option != "--help"
    }
    missing_options = sorted(
        option for option in long_options if option not in cli_text
    )
    assert not missing_options

    subparsers = next(
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    missing_commands = sorted(
        command for command in subparsers.choices if f"| `{command}` |" not in cli_text
    )
    assert not missing_commands

    # Descend through every nested parser. Checking only the root and each
    # immediate child missed options on commands such as `watch run`,
    # `lineage impact`, and `migrate config` even though this page calls itself
    # the CLI reference.
    undocumented: dict[str, list[str]] = {}
    pending = [((name,), child) for name, child in subparsers.choices.items()]
    while pending:
        path, subparser = pending.pop()
        absent = sorted(
            option
            for action in subparser._actions
            for option in action.option_strings
            if option.startswith("--") and option != "--help" and option not in cli_text
        )
        if absent:
            undocumented[" ".join(path)] = absent

        nested = next(
            (
                action
                for action in subparser._actions
                if isinstance(action, argparse._SubParsersAction)
            ),
            None,
        )
        if nested is not None:
            pending.extend(
                (path + (name,), child) for name, child in nested.choices.items()
            )
    assert not undocumented, (
        f"subcommand options missing from docs/CLI.md: {undocumented}. A flag "
        "nobody documents is a flag nobody finds."
    )


def test_generated_cli_index_matches_the_parser() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/generate_cli_reference.py", "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr


def test_cli_reference_documents_exactly_the_exit_codes_that_exist() -> None:
    """The exit-code table is the contract CI scripts are written against.

    `docs/CLI.md` says "Treat every nonzero value as a failed quality gate", so a
    code that exists but is undocumented is a value someone's `if [ $? -eq N ]`
    has never seen, and a documented code with no enum member is an instruction
    to handle something that can never happen. Neither shows up in any other
    test: the sibling guards above cover options and subcommands only.

    Three independent sources, compared pairwise - the enum, the table, and the
    source that actually returns the values.
    """
    from heldtospec.errors import ExitCode

    text = (REPO_ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
    section = text.split("\n## Exit codes\n", 1)[1]
    documented = {
        int(code) for code in re.findall(r"^\| `(\d+)` \|", section, re.MULTILINE)
    }
    assert documented, "the exit-code table was not found or its shape changed"
    assert documented == {int(member) for member in ExitCode}


def test_every_documented_exit_code_is_actually_produced() -> None:
    """A code nothing returns is dead documentation. Read from the source rather
    than asserted from a list, so a member that stops being used fails here."""
    from heldtospec.errors import ExitCode

    sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (REPO_ROOT / "src" / "heldtospec").rglob("*.py")
        if path.name != "errors.py"
    )
    unused = sorted(
        member.name for member in ExitCode if f"ExitCode.{member.name}" not in sources
    )
    assert not unused, f"exit codes defined and documented but never returned: {unused}"


def test_cli_reference_representative_commands_parse() -> None:
    """Every command advertised in the subcommand table must match argparse."""
    text = (REPO_ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
    section = text.split("\n## Subcommands\n", 1)[1].split("\n## Output formats\n", 1)[
        0
    ]
    commands = re.findall(
        r"^\| `[^`]+` \|.*?\| `heldtospec ([^`]+)` \|$", section, re.MULTILINE
    )
    assert len(commands) == 13

    parser = create_parser()
    for command in commands:
        parser.parse_args(shlex.split(command))


def test_current_documentation_commands_parse_with_the_real_cli() -> None:
    """Keep standalone shell examples aligned with argparse, not just prose."""
    parser = create_parser()
    failures = []
    command_count = 0

    for path in _current_markdown_files():
        for line_number, raw_line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            command = raw_line.strip().removeprefix("$ ").strip()
            if not command.startswith("heldtospec "):
                continue
            if command.endswith("\\") or "<Tab>" in command:
                continue
            if re.search(r"\[(?:command|options?)\]", command, flags=re.IGNORECASE):
                continue

            # Parse the HeldToSpec invocation, not a following shell pipeline or
            # redirection. shlex's comment handling also removes explanatory
            # comments from README command examples without damaging quotes.
            command = re.split(r"\s(?:\||>{1,2})\s", command, maxsplit=1)[0]
            argv = shlex.split(command, comments=True)[1:]
            command_count += 1
            try:
                parser.parse_args(argv)
            except SystemExit as exc:
                # argparse's version action exits successfully after printing;
                # parse errors use a nonzero exit and remain failures.
                if exc.code != 0:
                    failures.append(
                        f"{path.relative_to(REPO_ROOT)}:{line_number}: {command}"
                    )

    assert command_count >= 70
    assert not failures


def test_example_configs_match_the_current_schema_and_scope_options() -> None:
    configs = []
    failures = []
    for path in sorted((REPO_ROOT / "examples").rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        if not set(data).intersection(
            {"sources", "data_sources", "validate", "analysis_tasks", "document"}
        ):
            continue
        configs.append(path)
        config = RootConfig.model_validate(data)
        failures.extend(
            _metric_input_shape_failures(config, str(path.relative_to(REPO_ROOT)))
        )
        for task in config.analysis_tasks:
            scope = get_scope(task.scope)
            scope._parse_and_validate_options_structure(task.scope_options, task.name)

    assert len(configs) >= 30
    assert not failures


def test_current_full_config_blocks_use_compatible_metric_input_shapes() -> None:
    failures = []
    config_count = 0
    for path in _current_markdown_files():
        text = path.read_text(encoding="utf-8")
        for index, match in enumerate(
            re.finditer(r"```ya?ml\n(.*?)```", text, flags=re.DOTALL), start=1
        ):
            try:
                data = yaml.safe_load(match.group(1))
                config = RootConfig.model_validate(data)
            except (yaml.YAMLError, ValueError):
                # Most YAML fences are intentionally partial field examples.
                continue
            if not (config.analysis_tasks and config.data_sources):
                continue
            config_count += 1
            failures.extend(
                _metric_input_shape_failures(
                    config,
                    f"{path.relative_to(REPO_ROOT)}:YAML block {index}",
                )
            )

    # This is only a guard against the collector silently finding nothing. Do
    # not make reader-facing pages duplicate complete configurations merely to
    # satisfy a test count; the README was intentionally reduced to one path.
    assert config_count >= 15
    assert not failures


def test_config_reference_complete_example_matches_schema() -> None:
    text = (REPO_ROOT / "docs" / "CONFIG_REFERENCE.md").read_text(encoding="utf-8")
    section = text.split("\n## Complete example\n", 1)[1]
    yaml_text = re.search(r"```yaml\n(.*?)```", section, flags=re.DOTALL)
    assert yaml_text is not None

    config = RootConfig.model_validate(yaml.safe_load(yaml_text.group(1)))
    assert config.data_sources
    assert config.analysis_tasks
    for task in config.analysis_tasks:
        scope = get_scope(task.scope)
        scope._parse_and_validate_options_structure(task.scope_options, task.name)


def test_every_config_field_is_mentioned_in_the_reference() -> None:
    """The model-to-doc direction, for the models that lacked it.

    `test_config_reference_lists_every_executable_model_field` below asserts
    that named fields appear in the reference's tables, which catches a field
    being *removed* from the docs. For `RootConfig` and
    `DataSourceDefinition` it also asserts the reverse. `FileSource`,
    `DatabaseSource` and `AnalysisTask` had only the first direction, so a
    field added to any of them -- 39 fields between them -- could ship
    undocumented without anything failing.

    This is deliberately loose about *where* a field is documented: the
    reference explains some options in prose rather than in the field table,
    and demanding a table row would push someone into padding the table
    rather than explaining the option. What it will not tolerate is a field
    the reference never mentions at all.
    """
    from heldtospec.config.models import AnalysisTask, DatabaseSource, FileSource

    text = (REPO_ROOT / "docs" / "CONFIG_REFERENCE.md").read_text(encoding="utf-8")

    undocumented: dict[str, list[str]] = {}
    for model in (FileSource, DatabaseSource, AnalysisTask):
        absent = sorted(name for name in model.model_fields if f"`{name}`" not in text)
        if absent:
            undocumented[model.__name__] = absent

    assert not undocumented, (
        f"config fields absent from docs/CONFIG_REFERENCE.md: {undocumented}. "
        "A field a user cannot find is a field they cannot use, and the "
        "reference is where they look."
    )


def test_config_reference_lists_every_executable_model_field() -> None:
    """Keep the hand-written field tables aligned with the strict models."""
    text = (REPO_ROOT / "docs" / "CONFIG_REFERENCE.md").read_text(encoding="utf-8")

    def table_fields(start: str, end: str) -> set[str]:
        section = text.split(start, 1)[1].split(end, 1)[0]
        return set(re.findall(r"^\| `([^`]+)` \|", section, flags=re.MULTILINE))

    assert {
        "version",
        "extends",
        "includes",
        "defaults",
        "metadata",
        "sources",
        "validate",
        "document",
        "metric_packages",
        "runtime",
        "degradation",
        "outputs",
    } <= table_fields("\n### Fields\n", "\n---\n\n## Sources")
    assert set(RootConfig.model_fields) - {"data_sources", "analysis_tasks"} <= {
        "version",
        "extends",
        "includes",
        "metadata",
        "document",
        "metric_packages",
        "degradation",
        "outputs",
        "runtime",
    }

    assert {
        "alias",
        "path",
        "cols",
        "rename",
        "row_query",
        "data_path",
        "xpath",
        "json_prefix",
        "json_columns_to_normalize",
        "table",
        "query",
        "sampling",
    } <= table_fields("\n#### FileSource fields\n", "\n#### Supported file formats")
    assert {
        "alias",
        "connection_uri",
        "query",
        "row_filter",
        "cols",
        "rename",
        "sampling",
    } <= table_fields("\n#### DatabaseSource fields\n", "\n#### Supported databases")
    assert {
        "name",
        "description",
        "dataset",
        "scope",
        "scope_options",
        "references",
        "group_by",
        "order_by",
        "sample_size",
        "sample_seed",
        "expr",
        "columns",
        "table",
        "checks",
        "column_metrics",
        "thresholds",
        "column_thresholds",
        "validators",
        "column_validators",
        "anomaly_detection",
    } <= table_fields(
        "\n### ValidationTask fields\n", "\n---\n\n### Cross-table references"
    )

    schema = RootConfig.model_json_schema(by_alias=True, mode="serialization")
    assert set(schema["$defs"]["DataSourceDefinition"]["properties"]) == {
        "name",
        "files",
        "join",
    }
    assert set(schema["$defs"]["RuntimeConfig"]["properties"]) == {
        "health",
        "logging",
    }


def test_getting_started_walkthrough_matches_runtime(tmp_path: Path) -> None:
    """Run the guide's first CSV and YAML blocks and pin its seven results."""
    text = (REPO_ROOT / "docs" / "GETTING_STARTED.md").read_text(encoding="utf-8")
    csv_match = re.search(r"```csv\n(.*?)```", text, flags=re.DOTALL)
    yaml_match = re.search(r"```yaml\n(.*?)```", text, flags=re.DOTALL)
    assert csv_match is not None
    assert yaml_match is not None

    (tmp_path / "data.csv").write_text(csv_match.group(1), encoding="utf-8")
    (tmp_path / "config.yaml").write_text(yaml_match.group(1), encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", "config.yaml", "--format", "json"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    rows = json.loads(completed.stdout)
    observed = {(row["metric"], row["column"]): row["value"] for row in rows}

    assert len(rows) == 7
    assert observed == {
        ("row_count", None): 4.0,
        ("column_null_percentage", "id"): 0.0,
        ("column_mean", "id"): 2.5,
        ("column_null_percentage", "name"): 0.0,
        ("column_mean", "name"): None,
        ("column_null_percentage", "score"): 25.0,
        ("column_mean", "score"): pytest.approx(91.33333333333333),
    }


def test_readme_quickstart_runs_without_a_source_checkout(tmp_path: Path) -> None:
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    quickstart = text.split("\n## Quick-start (5 minutes)\n", 1)[1].split("\n---\n", 1)[
        0
    ]
    yaml_match = re.search(r"```yaml\n(.*?)```", quickstart, flags=re.DOTALL)
    csv_match = re.search(r"```csv\n(.*?)```", quickstart, flags=re.DOTALL)
    assert yaml_match is not None and csv_match is not None
    (tmp_path / "data.csv").write_text(csv_match.group(1), encoding="utf-8")

    config_path = tmp_path / "my_config.yaml"
    config_path.write_text(yaml_match.group(1), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(config_path),
            "--format",
            "json",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    rows = json.loads(completed.stdout)

    assert rows
    assert any(row["metric"] == "row_count" and row["value"] == 2 for row in rows)


def test_custom_metric_integration_tutorial_executes(tmp_path: Path) -> None:
    """Run the guide's complete plugin example in an isolated interpreter."""
    text = (REPO_ROOT / "docs" / "CUSTOM_METRICS.md").read_text(encoding="utf-8")
    section = text.split("\n### Integration testing\n", 1)[1].split("\n---", 1)[0]
    python_block = re.search(r"```python\n(.*?)```", section, flags=re.DOTALL)
    assert python_block is not None

    tutorial_test = tmp_path / "test_custom_metric_tutorial.py"
    tutorial_test.write_text(textwrap.dedent(python_block.group(1)), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(tutorial_test)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_feature_overview_extension_examples_execute() -> None:
    """The short extension examples must be complete, importable programs."""
    text = (REPO_ROOT / "docs" / "FEATURES.md").read_text(encoding="utf-8")
    section = text.split("\n## Extensibility\n", 1)[1].split(
        "\n---\n\n## Performance features", 1
    )[0]
    blocks = re.findall(r"```python\n(.*?)```", section, flags=re.DOTALL)

    assert len(blocks) == 3
    for block in blocks:
        completed = subprocess.run(
            [sys.executable, "-c", textwrap.dedent(block)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr


def test_custom_data_source_interface_example_executes() -> None:
    """The guide's advertised protocol must be a complete Python snippet."""
    text = (REPO_ROOT / "docs" / "CUSTOM_DATA_SOURCES.md").read_text(encoding="utf-8")
    python_block = re.search(r"```python\n(.*?)```", text, flags=re.DOTALL)
    assert python_block is not None

    completed = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(python_block.group(1))],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_documented_heldtospec_imports_resolve() -> None:
    """Every HeldToSpec name imported by a current Python example must exist."""
    failures = []
    pattern = re.compile(r"```(?:python|py)\n(.*?)```", flags=re.DOTALL)

    def is_core_import(name: str) -> bool:
        return name == "heldtospec" or name.startswith("heldtospec.")

    for path in _current_markdown_files():
        for index, match in enumerate(
            pattern.finditer(path.read_text(encoding="utf-8")), start=1
        ):
            tree = ast.parse(textwrap.dedent(match.group(1)))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if not is_core_import(node.module):
                        continue
                    try:
                        module = importlib.import_module(node.module)
                    except ImportError as error:
                        failures.append(
                            f"{path.relative_to(REPO_ROOT)}:block {index}: "
                            f"cannot import {node.module}: {error}"
                        )
                        continue
                    for imported in node.names:
                        if imported.name != "*" and not hasattr(module, imported.name):
                            failures.append(
                                f"{path.relative_to(REPO_ROOT)}:block {index}: "
                                f"{node.module}.{imported.name} does not exist"
                            )
                elif isinstance(node, ast.Import):
                    for imported in node.names:
                        if not is_core_import(imported.name):
                            continue
                        try:
                            importlib.import_module(imported.name)
                        except ImportError as error:
                            failures.append(
                                f"{path.relative_to(REPO_ROOT)}:block {index}: "
                                f"cannot import {imported.name}: {error}"
                            )

    assert not failures


def test_environment_reference_covers_direct_runtime_reads() -> None:
    """Environment variables read by shipped code must appear in the reference."""
    pattern = re.compile(r"os\.(?:getenv|environ\.get)\(\s*[\"']([A-Z][A-Z0-9_]+)[\"']")
    runtime_variables = set()
    for path in sorted((REPO_ROOT / "src" / "heldtospec").rglob("*.py")):
        runtime_variables.update(pattern.findall(path.read_text(encoding="utf-8")))

    text = (REPO_ROOT / "docs" / "ENV_REFERENCE.md").read_text(encoding="utf-8")
    missing = sorted(name for name in runtime_variables if f"`{name}`" not in text)
    assert not missing


def test_library_usage_result_attribute_table_matches_the_object() -> None:
    """Do not present serialized-only fields as ValidationResult attributes."""
    import dataclasses

    from heldtospec.api import ValidationResult

    text = (REPO_ROOT / "docs" / "LIBRARY_USAGE.md").read_text(encoding="utf-8")
    section = text.split("`ValidationResult` has these public attributes:", 1)[1].split(
        "The serialized envelope", 1
    )[0]
    documented = set(re.findall(r"^\| `([^`]+)` \|", section, flags=re.MULTILINE))
    available = {field.name for field in dataclasses.fields(ValidationResult)} | {
        name
        for name, value in vars(ValidationResult).items()
        if isinstance(value, property)
    }

    assert documented <= available
    assert "validation_status" not in documented
    assert "`validation_status`" in text.split("The serialized envelope", 1)[1]


def test_checked_in_json_schema_matches_root_config() -> None:
    schema_path = REPO_ROOT / "docs" / "schemas" / "heldtospec-config-schema.json"
    checked_in = json.loads(schema_path.read_text(encoding="utf-8"))
    expected = RootConfig.model_json_schema(by_alias=True, mode="serialization")
    assert checked_in == expected
    assert "sources" in checked_in["properties"]
    assert "validate" in checked_in["properties"]
    assert "data_sources" not in checked_in["properties"]
    assert "analysis_tasks" not in checked_in["properties"]
    task_properties = checked_in["$defs"]["AnalysisTask"]["properties"]
    assert "checks" in task_properties
    assert "default_metrics" not in task_properties


def test_every_public_config_property_has_editor_help() -> None:
    """Every property promised as an editor hover has a useful description."""
    schema = RootConfig.model_json_schema(by_alias=True, mode="serialization")
    missing: list[str] = []

    def visit(node: Any, path: str = "$") -> None:
        if not isinstance(node, dict):
            return

        properties = node.get("properties", {})
        if isinstance(properties, dict):
            for name, subschema in properties.items():
                property_path = f"{path}.{name}"
                if not str(subschema.get("description", "")).strip():
                    missing.append(property_path)
                visit(subschema, property_path)

        definitions = node.get("$defs", {})
        if isinstance(definitions, dict):
            for name, subschema in definitions.items():
                visit(subschema, f"{path}.$defs.{name}")

        for key in ("items", "additionalProperties"):
            visit(node.get(key), path)
        for key in ("allOf", "anyOf", "oneOf"):
            choices = node.get(key, [])
            if isinstance(choices, list):
                for choice in choices:
                    visit(choice, path)

    visit(schema)
    assert not missing, f"schema properties without editor help: {missing}"


def test_accepted_adrs_do_not_publish_unfinished_or_retired_contracts() -> None:
    retired = re.compile(
        r"\bValidationResults\b"
        r"|validate\(config_dict\)"
        r"|validate\([^\n]*fail_fast=True"
        r"|^\s*type:\s*duckdb\s*$"
    )
    failures = []
    for path in _accepted_adr_files():
        text = path.read_text(encoding="utf-8")
        if "- [ ]" in text:
            failures.append(f"{path.relative_to(REPO_ROOT)}: unchecked work item")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if retired.search(line):
                failures.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {line}")
    assert not failures


def test_accepted_adr_python_examples_are_syntactically_valid() -> None:
    failures = []
    pattern = re.compile(r"```(?:python|py)\n(.*?)```", flags=re.DOTALL)
    for path in _accepted_adr_files():
        for index, match in enumerate(
            pattern.finditer(path.read_text(encoding="utf-8")), start=1
        ):
            try:
                compile(
                    textwrap.dedent(match.group(1)),
                    f"{path.relative_to(REPO_ROOT)} Python block {index}",
                    "exec",
                )
            except SyntaxError as exc:
                failures.append(
                    f"{path.relative_to(REPO_ROOT)}:block {index}: {exc.msg}"
                )
    assert not failures


def test_current_documentation_python_examples_are_syntactically_valid() -> None:
    failures = []
    pattern = re.compile(r"```(?:python|py)\n(.*?)```", flags=re.DOTALL)
    block_count = 0
    for path in _current_markdown_files():
        for index, match in enumerate(
            pattern.finditer(path.read_text(encoding="utf-8")), start=1
        ):
            block_count += 1
            try:
                compile(
                    textwrap.dedent(match.group(1)),
                    f"{path.relative_to(REPO_ROOT)} Python block {index}",
                    "exec",
                )
            except SyntaxError as exc:
                failures.append(
                    f"{path.relative_to(REPO_ROOT)}:block {index}: {exc.msg}"
                )

    assert block_count >= 80
    assert not failures


def test_output_plugin_adr_lists_every_builtin_output() -> None:
    source_names = set()
    decorator = re.compile(r'@register_output\(["\']([^"\']+)["\']\)')
    for path in (REPO_ROOT / "src" / "heldtospec" / "output").glob("*.py"):
        source_names.update(decorator.findall(path.read_text(encoding="utf-8")))

    text = (REPO_ROOT / "docs" / "ADR" / "0020-output-target-plugins.md").read_text(
        encoding="utf-8"
    )
    table = text.split("### Built-in outputs", 1)[1].split("###", 1)[0]
    documented = set(re.findall(r"^\| `([^`]+)` \|", table, flags=re.MULTILINE))
    assert documented == source_names


def test_config_reference_lists_every_supported_file_extension() -> None:
    from heldtospec.ingest import list_supported_extensions

    text = (REPO_ROOT / "docs" / "CONFIG_REFERENCE.md").read_text(encoding="utf-8")
    missing = [
        extension
        for extension in list_supported_extensions()
        if f"`{extension}`" not in text
    ]
    assert not missing


def test_current_docs_do_not_use_retired_cli_spellings() -> None:
    retired = re.compile(
        r"\bheldtospec\s+(?:run|validate|build)\b"
        r"|\bheldtospec(?:\s+-v{1,3})\s+run\b"
        r"|\bpython\s+-m\s+heldtospec\.cli(?:\.main)?\b"
        r"|\bheldtospec\s+config\s+migrate\b"
        r"|\bheldtospec\s+migrate\s+from-gx\b"
        r"|\bheldtospec\s+dbt\s+export\b"
        r"|^\s*heldtospec\s+plugins(?:\s+--[^\s]+)?\s*$"
        r"|--validate-only\b",
        flags=re.MULTILINE,
    )
    matches = []
    for path in _current_markdown_files():
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if retired.search(line):
                matches.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {line}")
    assert not matches


def test_current_python_fences_are_syntactically_valid() -> None:
    failures = []
    pattern = re.compile(r"```(?:python|py)\n(.*?)```", flags=re.DOTALL)
    for path in _current_markdown_files():
        text = path.read_text(encoding="utf-8")
        for index, match in enumerate(pattern.finditer(text), start=1):
            try:
                compile(
                    textwrap.dedent(match.group(1)),
                    f"{path.relative_to(REPO_ROOT)} Python block {index}",
                    "exec",
                )
            except SyntaxError as exc:
                failures.append(
                    f"{path.relative_to(REPO_ROOT)}:block {index}: {exc.msg}"
                )
    assert not failures


def test_current_relative_markdown_links_resolve() -> None:
    missing = []
    pattern = re.compile(r"(?<!!)\[[^]]+\]\(([^)]+)\)")
    for path in _current_markdown_files():
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            raw_target = match.group(1).strip().split()[0].strip("<>")
            if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = raw_target.split("#", 1)[0]
            if not target:
                continue
            if not (path.parent / target).resolve().exists():
                line = text.count("\n", 0, match.start()) + 1
                missing.append(f"{path.relative_to(REPO_ROOT)}:{line}: {raw_target}")
    assert not missing


def test_current_docs_do_not_advertise_removed_configuration_hooks() -> None:
    retired = re.compile(
        r"\bHELDTOSPEC_(?:METRIC_PATH|STREAMING)\b"
        r"|\bdata_view_strategy\b"
        r"|\b(?:gcs|az)://"
        # `pip install heldtospec[...]` was banned while nothing was published.
        # 0.4.0 is on PyPI, so it is now the documented user install. The
        # extension packages are still source-only, so their index form stays
        # banned.
        r"|\bpip install [\"']?heldtospec-(?:ml|llm|stats)\b"
    )
    matches = []
    for path in _current_markdown_files():
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if retired.search(line):
                matches.append(f"{path.relative_to(REPO_ROOT)}:{line_number}: {line}")
    assert not matches


def test_docs_contain_no_pointer_files_or_symlinks() -> None:
    docs = REPO_ROOT / "docs"
    symlinks = [
        path.relative_to(REPO_ROOT) for path in docs.rglob("*") if path.is_symlink()
    ]
    pointer_files = []
    for path in docs.rglob("*.md"):
        content = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"\.\.?/[\w./-]+\.md?", content):
            pointer_files.append(path.relative_to(REPO_ROOT))

    assert not symlinks
    assert not pointer_files
