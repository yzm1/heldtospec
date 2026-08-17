from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from quivra.migrate.gx.mappings import ExpectationMapper, QuivraCheckDef
from quivra.migrate.gx.parser import GXExpectation, GXSuite


@dataclass
class MigrationResult:
    """Result of a migration operation."""

    config: dict[str, Any]
    supported_specs: list[GXExpectation] = field(default_factory=list)
    unsupported_specs: list[GXExpectation] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        total = len(self.supported_specs) + len(self.unsupported_specs)
        if total == 0:
            return 1.0  # Empty is 100% successful? Or 0? Let's say 1.0 because nothing failed.
        return len(self.supported_specs) / total


def generate_config(
    suite: GXSuite,
    source_name: str = "migrated_source",
    file_path: str = "REPLACE_ME.csv",
) -> MigrationResult:
    """
    Generate a Quivra configuration from a GX Suite.

    Args:
        suite: The parsed GX suite.
        source_name: Name to give the data source in the Quivra config.
        file_path: Placeholder path for the data file (user needs to fill this).

    Returns:
        MigrationResult containing the config dict and migration stats.
    """

    checks: list[Any] = []
    supported = []
    unsupported = []

    for exp in suite.expectations:
        check_def = ExpectationMapper.map(exp.type, exp.kwargs)

        if check_def:
            supported.append(exp)

            # Construct the check dictionary
            # `{name: ..., parameters: {...}}`, which is the config language.
            #
            # This emitted `{metric_name: {...params, ...thresholds}}`, a
            # shorthand quivra does not accept, so every GX migration produced
            # a config that failed to load:
            #
            #   analysis_tasks.0.checks.0.ParameterizedMetric.name: Field required
            #   analysis_tasks.0.checks.0.ParameterizedMetric.column_null_percentage:
            #       unknown option 'column_null_percentage'
            #
            # Third generator found emitting this same shorthand, after
            # infer/generator.py and the interactive builder (Finding 87).
            check_body = {}
            if check_def.params:
                check_body.update(check_def.params)
            if check_def.thresholds:
                check_body.update(check_def.thresholds)

            if check_body:
                check_item = {"name": check_def.name, "parameters": check_body}
            else:
                # A metric taking no parameters is just its name.
                check_item = check_def.name

            checks.append(check_item)
        else:
            unsupported.append(exp)
            # We add a comment placeholder for unsupported ones?
            # It's hard to inject comments into a python dict -> yaml dump
            # unless we use a specialized library or post-processing.
            # For now, we will omit them from the 'checks' list but track them
            # so the CLI can report them.

    # Build the full config structure
    config = {
        "version": "v0.2",
        "data_sources": [
            {
                "name": source_name,
                "files": [
                    {
                        "alias": "main",
                        "path": file_path,
                    }
                ],
            }
        ],
        "analysis_tasks": [
            {
                "name": suite.name,  # 'name' is the validation task name
                "dataset": source_name,
                "scope": "table",  # We use table scope to allow mixed column checks
                "checks": checks,
            }
        ],
    }

    return MigrationResult(
        config=config, supported_specs=supported, unsupported_specs=unsupported
    )
