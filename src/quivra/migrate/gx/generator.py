from dataclasses import dataclass, field
from typing import Any

from quivra.config.versioning import CURRENT_CONFIG_VERSION
from quivra.log import logger
from quivra.migrate.gx.mappings import ExpectationMapper, QuivraCheckDef
from quivra.migrate.gx.parser import GXExpectation, GXSuite

# What an entry the parser could not read is reported as. It reaches the
# user through the CLI's 'Unsupported Expectations' table, which groups
# `unsupported_specs` by `.type`.
UNREADABLE = "<unreadable entry>"


def _check_item(check: QuivraCheckDef) -> Any:
    """A check entry: `{name, parameters}`, or the bare name when it takes none.

    `parameters` carries *metric* arguments only. Thresholds are emitted
    separately - see `generate_config`.
    """
    if check.params:
        return {"name": check.name, "parameters": dict(check.params)}
    return check.name


def _threshold_map(checks: list[QuivraCheckDef]) -> dict[str, Any]:
    """Thresholds keyed by metric name, as the task-level `thresholds` map."""
    thresholds: dict[str, Any] = {}
    for check in checks:
        if not check.thresholds:
            continue
        if check.name in thresholds and thresholds[check.name] != check.thresholds:
            logger.warning(
                "Two expectations map to '%s' with different thresholds; "
                "keeping the last one (%s).",
                check.name,
                check.thresholds,
            )
        thresholds[check.name] = check.thresholds
    return thresholds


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

    supported = []
    unsupported = []
    table_checks: list[QuivraCheckDef] = []
    column_checks: list[QuivraCheckDef] = []

    # Entries the parser could not read at all are counted as unsupported
    # rather than forgotten. They were in the user's file and they did not
    # migrate, so leaving them out of the denominator made `success_rate`
    # report 100% for a suite two thirds of which had been thrown away.
    for reason in suite.skipped:
        unsupported.append(
            GXExpectation(type=UNREADABLE, kwargs={}, meta={"reason": reason})
        )

    for exp in suite.expectations:
        check_def = ExpectationMapper.map(exp.type, exp.kwargs)
        if check_def is None:
            unsupported.append(exp)
            # Unsupported expectations are tracked here and reported by the
            # CLI, but deliberately not written into the config: a plain
            # dict -> yaml.dump cannot carry comments, so the `# TODO: Manual
            # migration needed for: ...` line that
            # docs/plans/PLAN_gx_migration.md section 4.3 asked for would need
            # a round-trip YAML library or post-processing. The user sees the
            # list on stdout instead. Recorded as IC-75.
            continue

        supported.append(exp)
        if check_def.column is None:
            table_checks.append(check_def)
        else:
            column_checks.append(check_def)

    # A threshold is not a metric parameter. Merging the two into `parameters`
    # produced a config that loaded and then failed on every single check:
    #
    #   Metric 'column_null_percentage' does not accept 'column', 'max'.
    #       It accepts: no parameters.
    #   Metric 'row_count' does not accept 'min', 'max'.
    #       It accepts: no parameters.
    #
    # Thresholds live in the task's own `thresholds` / `column_thresholds`
    # maps, keyed by metric name, which is how a hand-written config expresses
    # them (see examples/analysis_tasks_showcase.yaml).
    tasks: list[dict[str, Any]] = []
    both = bool(table_checks) and bool(column_checks)

    if table_checks:
        tasks.append(
            {
                "name": f"{suite.name}_table" if both else suite.name,
                "dataset": source_name,
                "scope": "table",
                "checks": [_check_item(c) for c in table_checks],
                "thresholds": _threshold_map(table_checks),
            }
        )

    if column_checks:
        # Column targeting is `scope: each_column` plus `column_metrics`, not a
        # `column` parameter - none of these metrics accept one.
        column_metrics: dict[str, list[Any]] = {}
        column_thresholds: dict[str, dict[str, Any]] = {}
        for check in column_checks:
            assert check.column is not None  # narrowed by the split above
            column_metrics.setdefault(check.column, []).append(_check_item(check))
            if check.thresholds:
                existing = column_thresholds.setdefault(check.column, {})
                if check.name in existing and existing[check.name] != check.thresholds:
                    logger.warning(
                        "Two expectations map to '%s' on column '%s' with "
                        "different thresholds; keeping the last one (%s).",
                        check.name,
                        check.column,
                        check.thresholds,
                    )
                existing[check.name] = check.thresholds

        tasks.append(
            {
                "name": f"{suite.name}_columns" if both else suite.name,
                "dataset": source_name,
                "scope": "each_column",
                "checks": [],
                "column_metrics": [
                    {"cols": [col], "metrics": metrics}
                    for col, metrics in column_metrics.items()
                ],
                "column_thresholds": column_thresholds,
            }
        )

    if not tasks:
        # Nothing mapped. Emit the task skeleton anyway so the user has
        # something to fill in - `success_rate` already says nothing migrated.
        tasks.append(
            {
                "name": suite.name,
                "dataset": source_name,
                "scope": "table",
                "checks": [],
            }
        )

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
                "files": [{"alias": "main", "path": file_path}],
            }
        ],
        "analysis_tasks": tasks,
    }

    return MigrationResult(
        config=config, supported_specs=supported, unsupported_specs=unsupported
    )
