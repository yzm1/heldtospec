import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from quivra.anomaly.baseline import BaselineStore
from quivra.anomaly.detectors import get_detector
from quivra.anomaly.models import (
    AnomalyConfig,
    AnomalyResult,
    Baseline,
    BaselineStats,
    MetricIdentity,
)
from quivra.log import logger


def learn_baselines(args):
    """Learn baselines from historical run data."""
    history_dir = Path(args.history_dir)
    if not history_dir.exists():
        logger.error(f"History directory not found: {history_dir}")
        sys.exit(1)

    logger.info(f"Learning baselines from {history_dir}...")

    # Load all JSON files
    all_results: list[dict[str, Any]] = []
    files = list(history_dir.glob("*.json"))
    if not files:
        logger.warning(f"No JSON files found in {history_dir}")
        return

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
        task = res.get("task")
        metric = res.get("metric")
        column = res.get("column")
        value = res.get("value")

        if not (dataset and task and metric):
            continue

        # Skip non-numeric values
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue

        identity = MetricIdentity(
            dataset=dataset, check_name=task, metric_name=metric, column=column
        )
        key = identity.to_key()

        if key not in metric_values:
            metric_values[key] = []
            metric_identities[key] = identity

        metric_values[key].append(float(value))

    # Compute baselines
    store = BaselineStore()
    count = 0

    for key, values in metric_values.items():
        if len(values) < args.min_samples:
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

        def quantile(p):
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


def show_status(args):
    """Show status of learned baselines."""
    store = BaselineStore()
    baselines = store.list_baselines()

    if not baselines:
        print("No baselines found.")
        return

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


def run_detection(args):
    """Run anomaly detection on current results."""
    # Import here to avoid circular dependency
    import tempfile

    from quivra.cli.main import run_pipeline
    from quivra.config.loader import ConfigLoader

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        tmp_path = tmp.name

    # Construct args for run_pipeline
    # We need to pass the config file and output format/file
    # args has `config`

    # We'll manually invoke the pipeline logic
    loader = ConfigLoader()
    config = loader.load_configs([Path(args.config)])

    # We need to run the pipeline.
    # Since `run_pipeline` is designed for CLI, it might print to stdout.
    # Let's try to use `quivra.evaluator` directly if possible, but `run_pipeline` handles DAG setup.

    # Hack: Call run_pipeline with output to temp file
    # We need to mock args object or pass explicit args if run_pipeline accepts them.
    # quivra.cli.main.run_pipeline takes `args`.

    class PipelineArgs:
        config = args.config
        data = None
        output_format = "json"
        output_file = tmp_path
        verbose = args.verbose
        validate = False  # Don't just validate, run it

    logger.info("Running pipeline to collect metrics...")
    exit_code = run_pipeline(PipelineArgs())

    if exit_code != 0:
        logger.error("Pipeline execution failed.")
        sys.exit(exit_code)

    # 2. Load results
    try:
        with open(tmp_path) as f:
            results = json.load(f)
    except Exception as e:
        logger.error(f"Failed to read pipeline results: {e}")
        sys.exit(1)
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    # 3. Detect anomalies
    store = BaselineStore()
    anomalies: list[AnomalyResult] = []

    # Create lookup for task configs
    task_configs = {t.name: t for t in config.analysis_tasks}

    # Default config from CLI args
    default_anomaly_config = AnomalyConfig(
        sensitivity=args.sensitivity, algorithm=args.algorithm
    )

    for res in results:
        dataset = res.get("dataset")
        task_name = res.get("task")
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
            # src.quivra.config.anomaly.AnomalyDetectionConfig vs src.quivra.anomaly.models.AnomalyConfig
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
    else:
        print("\nNo anomalies detected.")
        sys.exit(0)

def register_watch_commands(subparsers):
    """Register watch subcommands."""
    watch_parser = subparsers.add_parser("watch", help="Anomaly detection commands")
    watch_subparsers = watch_parser.add_subparsers(dest="watch_command", help="Watch commands")
    
    # Learn
    learn_parser = watch_subparsers.add_parser("learn", help="Learn baselines from history")
    learn_parser.add_argument("--history-dir", required=True, help="Directory containing historical JSON run results")
    learn_parser.add_argument("--min-samples", type=int, default=10, help="Minimum samples required to learn baseline")
    
    # Status
    status_parser = watch_subparsers.add_parser("status", help="Show baseline status")
    
    # Run
    run_parser = watch_subparsers.add_parser("run", help="Run pipeline and detect anomalies")
    run_parser.add_argument("-c", "--config", required=True, help="Path to configuration file")
    run_parser.add_argument("--sensitivity", choices=["low", "medium", "high"], default="medium", help="Anomaly detection sensitivity")
    run_parser.add_argument("--algorithm", choices=["zscore", "iqr", "mad"], default="zscore", help="Detection algorithm")
    run_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
