from dataclasses import dataclass, field
from typing import Any

from quivra.config.versioning import CURRENT_CONFIG_VERSION
from quivra.migrate.gx.mappings import ExpectationMapper
from quivra.migrate.gx.parser import GXExpectation, GXSuite


@dataclass
class MigrationResult:
    """Result of a migration operation."""

    config: dict[str, Any]
    supported_specs: list[GXExpectation] = field(default_factory=list)
    unsupported_specs: list[GXExpectation] = field(default_factory=list)

    @property
    def success_rate(self) -> float | None:
        """Fraction of the suite's expectations that mapped to a check.

        ``None`` when the suite had no expectations at all. This used to
        return ``1.0``, above a comment that asked the question and picked
        the flattering answer - so ``quivra migrate gx`` on an empty or
        unparsed suite printed::

            Supported Expectations     0
            Unsupported Expectations   0
            Success Rate           100.0%

        and wrote a config with ``checks: []``. Nothing failed, but nothing
        succeeded either, and 100% is the one answer that cannot be right.
        Callers must render ``None`` rather than format it as a percentage.
        """
        total = len(self.supported_specs) + len(self.unsupported_specs)
        if total == 0:
            return None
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
            # Unsupported expectations are tracked here and reported by the
            # CLI, but deliberately not written into the config: a plain
            # dict -> yaml.dump cannot carry comments, so the `# TODO:
            # Manual migration needed for: ...` line that
            # docs/plans/PLAN_gx_migration.md section 4.3 asked for would need a
            # round-trip YAML library or post-processing. The user sees the
            # list on stdout instead. Recorded as IC-75.

    # Build the full config structure
    config = {
        # Derived, not hardcoded. `config/versioning.py:168` carries a
        # comment about a hardcoded 0.3 that had already drifted from
        # CURRENT_CONFIG_VERSION once in this repo; this was the second
        # copy of the same literal. Same value today (v0.2), so nothing
        # changes until the schema does - which is the point.
        "version": str(CURRENT_CONFIG_VERSION),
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
