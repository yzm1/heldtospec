from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from heldtospec.anomaly.baseline import BaselineStore
from heldtospec.anomaly.detectors import get_detector
from heldtospec.anomaly.models import (
    AnomalyConfig,
    AnomalyResult,
    Baseline,
    BaselineStats,
    MetricIdentity,
)
from heldtospec.errors import ExitCode

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from argparse import Namespace


def learn_baselines(args: Namespace) -> int:
    """Learn baselines from historical run data. Returns an exit code.

    This returned None while `main.py` called `sys.exit(0)`, so "no history to
    learn from" reported success having learned nothing - and a caller
    scripting `watch learn` before `watch run` had no way to tell.
    """
    history_dir = Path(args.history_dir)
    if not history_dir.exists():
        logger.error(f"History directory not found: {history_dir}")
        return ExitCode.CONFIG_ERROR

    logger.info(f"Learning baselines from {history_dir}...")

    # Load all JSON files
    all_results: list[dict[str, Any]] = []
    files = list(history_dir.glob("*.json"))
    if not files:
        logger.error(f"No JSON files found in {history_dir}")
        return ExitCode.CONFIG_ERROR

    for json_file in files:
        try:
            with open(json_file) as f:
                data = json.load(f)
                if isinstance(data, list):
                    all_results.extend(data)
        except Exception as e:
            logger.warning(f"Failed to load {json_file}: {e}")

    # Group values by metric identity
    metric_values: dict[str, list[float]] = {}
    metric_identities: dict[str, MetricIdentity] = {}

    for res in all_results:
        # Extract identity
        dataset = res.get("dataset")
        task_name = res.get("task_name")
        metric = res.get("metric")
        column = res.get("column")
        value = res.get("value")

        if not (dataset and task_name and metric):
            continue

        # Skip non-numeric values
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue

        identity = MetricIdentity(
            dataset=dataset, check_name=task_name, metric_name=metric, column=column
        )
        key = identity.to_key()

        if key not in metric_values:
            metric_values[key] = []
            metric_identities[key] = identity

        metric_values[key].append(float(value))

    # Compute baselines
    store = BaselineStore()
    count = 0
    skipped_for_samples = 0

    for key, values in metric_values.items():
        if len(values) < args.min_samples:
            skipped_for_samples += 1
            logger.debug(
                f"Skipping {key}: insufficient samples ({len(values)} < {args.min_samples})"
            )
            continue

        # Compute all stats
        n = len(values)
        mean = statistics.mean(values)
        stddev = statistics.stdev(values) if n > 1 else 0.0
        median = statistics.median(values)
        mn = min(values)
        mx = max(values)

        # Quartiles
        sorted_vals = sorted(values)

        def quantile(
            p: float, n: int = n, sorted_vals: list[float] = sorted_vals
        ) -> float:
            idx = (n - 1) * p
            i = int(idx)
            rem = idx - i
            if i >= n - 1:
                return sorted_vals[-1]
            return sorted_vals[i] * (1 - rem) + sorted_vals[i + 1] * rem

        q1 = quantile(0.25)
        q3 = quantile(0.75)

        # MAD
        abs_devs = [abs(x - median) for x in values]
        mad = statistics.median(abs_devs)

        stats = BaselineStats(
            sample_count=n,
            mean=mean,
            stddev=stddev,
            min=mn,
            max=mx,
            median=median,
            q1=q1,
            q3=q3,
            mad=mad,
        )

        baseline = Baseline(
            identity=metric_identities[key],
            stats=stats,
            recent_values=values[-30:],  # Keep last 30
        )
        store.save(baseline)
        count += 1

    logger.info(f"Successfully learned {count} baselines.")

    # Learning nothing is not success: a later `watch run` would then have no
    # baseline to compare against and would silently detect nothing. But the
    # message has to name the actual reason - my first version blamed
    # "no usable numeric values" for what was really the --min-samples gate,
    # which would have sent someone hunting the wrong problem.
    if count == 0:
        if skipped_for_samples:
            logger.error(
                "No baselines learned: all %d metric(s) had fewer than "
                "--min-samples (%d) values. Collect more history, or lower "
                "--min-samples.",
                skipped_for_samples,
                args.min_samples,
            )
        else:
            logger.error(
                "No baselines learned: the history files contained no usable "
                "numeric metric values (each record needs dataset, task_name, "
                "metric and a numeric value)."
            )
        return ExitCode.CONFIG_ERROR

    return ExitCode.SUCCESS


def show_status(args: Namespace) -> int:
    """Show status of learned baselines. Returns an exit code."""
    store = BaselineStore()
    baselines = store.list_baselines()

    if not baselines:
        print("No baselines found.")
        return ExitCode.SUCCESS

    print(
        f"{'Metric':<50} | {'Samples':<8} | {'Mean':<10} | {'StdDev':<10} | {'Median':<10}"
    )
    print("-" * 100)

    for b in sorted(baselines, key=lambda x: x.identity.to_key()):
        key = b.identity.to_key()
        # Truncate key if too long
        if len(key) > 48:
            key = key[:45] + "..."

        stats = b.stats
        mean_str = f"{stats.mean:.2f}" if stats.mean is not None else "N/A"
        std_str = f"{stats.stddev:.2f}" if stats.stddev is not None else "N/A"
        med_str = f"{stats.median:.2f}" if stats.median is not None else "N/A"

        print(
            f"{key:<50} | {stats.sample_count:<8} | {mean_str:<10} | {std_str:<10} | {med_str:<10}"
        )

    return ExitCode.SUCCESS


def run_detection(args: Namespace) -> NoReturn:
    """Run anomaly detection on current results."""
    # Import here to avoid circular dependency
    from heldtospec.cli.main import run_pipeline
    from heldtospec.config.loader import ConfigLoader

    # Import health components
    from heldtospec.health import HealthServer

    loader = ConfigLoader()
    config = loader.load_configs([Path(args.config)])

    # Without this the registry is empty and every metric in the config fails
    # with "Metric 'row_count' not found. Available metrics: None registered."
    # `main.py`, `lineage.py` and `plugins.py` each load metrics before doing
    # anything with a config; this path called run_pipeline directly and did
    # not, so `watch run` could not evaluate anything at all.
    from heldtospec.metric_loader import discover_and_load_all_metrics

    discover_and_load_all_metrics(current_config=config)

    # Setup Health Server
    health_server = None
    if hasattr(config, "runtime") and config.runtime and config.runtime.health.enabled:
        try:
            health_server = HealthServer(
                host=config.runtime.health.host, port=config.runtime.health.port
            )
            health_server.start()
        except Exception as e:
            logger.warning(f"Failed to start health server: {e}")

    try:
        logger.info("Running pipeline for anomaly detection...")

        # Run pipeline directly
        results_df, exit_code, violations = run_pipeline(cfg=config)

        if exit_code != 0:
            logger.error("Pipeline execution failed.")
            sys.exit(exit_code)

        results = results_df.to_dicts()

    except Exception as e:
        logger.error(f"Execution failed: {e}")
        sys.exit(1)
    finally:
        if health_server:
            health_server.stop()

    # 3. Detect anomalies
    store = BaselineStore()
    anomalies: list[AnomalyResult] = []
    skipped: list[tuple[object, int, int]] = []

    # Create lookup for task configs
    task_configs = {t.name: t for t in config.analysis_tasks}

    # Default config from CLI args
    default_anomaly_config = AnomalyConfig(
        sensitivity=args.sensitivity, algorithm=args.algorithm
    )

    for res in results:
        dataset = res.get("dataset")
        task_name = res.get("task_name")
        metric = res.get("metric")
        column = res.get("column")
        value = res.get("value")

        if not (dataset and task_name and metric):
            continue

        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue

        identity = MetricIdentity(
            dataset=dataset, check_name=task_name, metric_name=metric, column=column
        )

        baseline = store.load(identity)
        if not baseline:
            # No baseline found
            continue

        # Determine effective config
        effective_config = default_anomaly_config
        task_def = task_configs.get(task_name)

        if task_def and task_def.anomaly_detection:
            # If task has specific anomaly config, use it
            # Note: This overrides CLI args completely for this task.
            # If we wanted CLI to override config, we'd need more complex logic.
            # Usually config > defaults, but CLI > config?
            # For now, let's say Config > CLI defaults, but if user explicitly passed CLI args...
            # Actually, args.sensitivity has a default "medium". We don't know if user typed it or it's default.
            # Let's assume Task Config takes precedence if present.

            # Map config model to anomaly model (they are slightly different classes/locations)
            # src.heldtospec.config.anomaly.AnomalyDetectionConfig vs src.heldtospec.anomaly.models.AnomalyConfig
            # They have same fields.
            ad = task_def.anomaly_detection
            if ad.enabled:
                effective_config = AnomalyConfig(
                    sensitivity=ad.sensitivity,
                    algorithm=ad.algorithm,
                    min_samples=ad.min_samples,
                )
            else:
                # Anomaly detection disabled for this task
                continue

        # `min_samples` existed on both config models, was plumbed here from
        # the task config - and was then read by nothing at all. A user asking
        # for `min_samples: 500` got a verdict from a baseline of two runs,
        # which is exactly the false alarm the setting is meant to suppress.
        # This is the only place that has both the setting and the sample
        # count, so the gate belongs here.
        sample_count = baseline.stats.sample_count
        if sample_count < effective_config.min_samples:
            logger.debug(
                "Skipping %s/%s/%s: baseline has %d samples, below min_samples=%d",
                dataset,
                task_name,
                metric,
                sample_count,
                effective_config.min_samples,
            )
            skipped.append((baseline, sample_count, effective_config.min_samples))
            continue

        detector = get_detector(effective_config.algorithm)
        result = detector.detect(float(value), baseline, effective_config)
        if result.is_anomaly:
            anomalies.append(result)

    # 4. Report
    if anomalies:
        print(f"\nDetected {len(anomalies)} anomalies:")
        print(f"{'Metric':<50} | {'Value':<10} | {'Expected':<20} | {'Severity':<8}")
        print("-" * 100)
        for a in anomalies:
            key = a.identity.to_key()
            if len(key) > 48:
                key = key[:45] + "..."

            exp = "N/A"
            if a.expected_range:
                exp = f"[{a.expected_range[0]:.2f}, {a.expected_range[1]:.2f}]"

            print(f"{key:<50} | {a.current_value:<10.2f} | {exp:<20} | {a.severity:<8}")
        sys.exit(1)  # Exit with error if anomalies found
    elif skipped:
        # "No anomalies detected" was printed here too, which is a different
        # statement from the truth: nothing was compared. `watch learn
        # --min-samples 2` -- the example in ANOMALY_DETECTION.md -- produces
        # baselines that `watch run` skips by its own default of 10, so the
        # documented workflow ends in a clean bill of health from a check that
        # never ran.
        shortest = min(count for _, count, _ in skipped)
        required = max(need for _, _, need in skipped)
        print(
            f"\nNothing was checked: {len(skipped)} metric(s) have baselines "
            f"below the {required}-sample minimum (the smallest has "
            f"{shortest}). Record more history and re-run `watch learn`, or "
            f"lower `min_samples`. This is not the same as no anomalies."
        )
        sys.exit(0)
    else:
        print("\nNo anomalies detected.")
        sys.exit(0)


def register_watch_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register watch subcommands."""
    watch_parser = subparsers.add_parser(
        "watch",
        help="Anomaly detection commands",
        description="Learn a baseline from past runs and flag results that depart from it. `learn` records a baseline, `run` validates and compares against one, and `status` reports what is currently stored.",
    )
    watch_subparsers = watch_parser.add_subparsers(
        dest="watch_command",
        # required=True, as `migrate` has. Without it, bare `heldtospec watch`
        # fell through the dispatch entirely and hit the main pipeline path,
        # reporting "-c/--config required for pipeline execution" - an error
        # about a flag the user never asked for.
        required=True,
        help="Watch commands",
    )

    # Learn
    learn_parser = watch_subparsers.add_parser(
        "learn", help="Learn baselines from history"
    )
    learn_parser.add_argument(
        "--history-dir",
        required=True,
        help="Directory containing historical JSON run results",
    )
    learn_parser.add_argument(
        "--min-samples",
        type=int,
        default=10,
        help="Minimum samples required to learn baseline",
    )

    # Status
    watch_subparsers.add_parser("status", help="Show baseline status")

    # Run
    run_parser = watch_subparsers.add_parser(
        "run", help="Run pipeline and detect anomalies"
    )
    run_parser.add_argument(
        "-c", "--config", required=True, help="Path to configuration file"
    )
    run_parser.add_argument(
        "--sensitivity",
        choices=["low", "medium", "high"],
        default="medium",
        help="Anomaly detection sensitivity",
    )
    run_parser.add_argument(
        "--algorithm",
        choices=["zscore", "iqr", "mad"],
        default="zscore",
        help="Detection algorithm",
    )
    run_parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose output"
    )
