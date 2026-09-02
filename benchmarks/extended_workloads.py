"""Extended steady-state, scale, stress, and connector benchmark workloads."""

from __future__ import annotations

import json
import os
import sqlite3
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import polars as pl
from generate_test_data import _build_frame
from workloads import Profile, Workload

from heldtospec.actions import ResultAction
from heldtospec.cancellation import CancellationToken
from heldtospec.cli.runner import run_pipeline
from heldtospec.config import (
    AnalysisTask,
    DatabaseSource,
    DataSourceDefinition,
    FileSource,
    RootConfig,
    ThresholdRule,
)
from heldtospec.errors import OperationCancelledError
from heldtospec.hooks.base import PipelineHook
from heldtospec.ingest import load_source
from heldtospec.memory import check_memory_available
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus
from heldtospec.timeout import TimeoutContext, TimeoutExpiredError

PR_WORKLOADS = (
    Workload("steady_ingest_parquet_100000x25", "steady", 100_000, "ingest", files=25),
    Workload("steady_metrics_bundle_100000x15", "steady", 100_000, "metrics", files=15),
    Workload("steady_pipeline_100000x8", "steady", 100_000, "pipeline", files=8),
    Workload("steady_config_load_x100", "steady", 100, "config"),
    Workload("e2e_outputs_history_hooks_100000", "e2e", 100_000),
    Workload("control_cancellation_latency", "control", variant="cancellation"),
    Workload("control_timeout_latency", "control", variant="timeout"),
    Workload("memory_preflight_overhead_10000", "control", 10_000, "memory"),
)

NIGHTLY_WORKLOADS = (
    *(
        Workload(f"scale_ingest_parquet_{rows}", "scale", rows, "ingest")
        for rows in (10_000, 100_000, 1_000_000, 10_000_000)
    ),
    *(
        Workload(f"scale_metrics_bundle_{rows}", "scale", rows, "metrics")
        for rows in (10_000, 100_000, 1_000_000, 5_000_000)
    ),
    Workload("cardinality_groups_10_of_1000000", "cardinality", 1_000_000, columns=10),
    Workload(
        "cardinality_groups_10000_of_1000000", "cardinality", 1_000_000, columns=10_000
    ),
    Workload(
        "cardinality_groups_900000_of_1000000",
        "cardinality",
        1_000_000,
        columns=900_000,
    ),
    Workload(
        "cardinality_skewed_1000000", "cardinality", 1_000_000, "skewed", columns=10_000
    ),
    *(
        Workload(f"join_stress_{variant}_200000", "join_stress", 200_000, variant)
        for variant in ("one_to_one", "many_to_one", "outer", "skewed", "multi_hop")
    ),
    Workload("join_stress_many_to_many_50000", "join_stress", 50_000, "many_to_many"),
    *(
        Workload(f"wide_schema_10000x{columns}", "wide_stress", 10_000, columns=columns)
        for columns in (100, 500, 1_000)
    ),
    *(
        Workload(f"small_files_{files}x100", "files_stress", 100, files=files)
        for files in (10, 100, 1_000)
    ),
    *(
        Workload(
            f"concurrent_pipelines_{workers}x4",
            "concurrency",
            100_000,
            files=4,
            columns=workers,
        )
        for workers in (1, 2, 4)
    ),
    Workload("difficult_nulls_strings_unicode_200000", "difficult", 200_000, "tabular"),
    Workload("difficult_nested_json_50000", "difficult", 50_000, "nested_json"),
)

CONNECTOR_WORKLOADS = (
    Workload("connector_sqlite_100000", "connector", 100_000, "sqlite"),
    Workload("connector_duckdb_100000", "connector", 100_000, "duckdb"),
    Workload("connector_streaming_json_250000", "connector", 250_000, "streaming_json"),
)

EXTERNAL_WORKLOADS = (
    Workload("connector_postgres_external", "connector", variant="postgres"),
    Workload("connector_s3_external", "connector", variant="s3"),
)


def workloads_for_profile(profile: Profile) -> tuple[Workload, ...]:
    return {
        "pr": PR_WORKLOADS,
        "nightly": NIGHTLY_WORKLOADS,
        "connectors": CONNECTOR_WORKLOADS,
        "external": EXTERNAL_WORKLOADS,
    }[profile]


def prepare_workload(workload: Workload, data_dir: Path) -> None:
    handlers = {
        "steady": _prepare_standard,
        "scale": _prepare_standard,
        "e2e": _prepare_standard,
        "control": _prepare_control,
        "cardinality": _prepare_cardinality,
        "join_stress": _prepare_join,
        "wide_stress": _prepare_wide,
        "files_stress": _prepare_files,
        "concurrency": _prepare_standard,
        "difficult": _prepare_difficult,
        "connector": _prepare_connector,
    }
    try:
        handlers[workload.kind](workload, data_dir)
    except KeyError as error:
        raise RuntimeError(
            f"unsupported extended benchmark kind: {workload.kind}"
        ) from error


def execute_workload(workload: Workload, data_dir: Path) -> float | None:
    handlers = {
        "steady": _run_steady,
        "scale": _run_scale,
        "e2e": _run_e2e,
        "control": _run_control,
        "cardinality": _run_cardinality,
        "join_stress": _run_join,
        "wide_stress": _run_wide,
        "files_stress": _run_files,
        "concurrency": _run_concurrency,
        "difficult": _run_difficult,
        "connector": _run_connector,
    }
    try:
        handler = handlers[workload.kind]
    except KeyError as error:
        raise RuntimeError(
            f"unsupported extended benchmark kind: {workload.kind}"
        ) from error
    started = time.perf_counter()
    duration = handler(workload, data_dir)
    return duration if duration is not None else time.perf_counter() - started


def _standard_path(rows: int, data_dir: Path) -> Path:
    return data_dir / f"extended_standard_{rows}.parquet"


def _prepare_standard(workload: Workload, data_dir: Path) -> None:
    if workload.variant == "config":
        _ensure_control_config(data_dir)
        return
    if workload.rows <= 0:
        return
    path = _standard_path(workload.rows, data_dir)
    if not path.exists():
        _build_frame(workload.rows, seed=73).write_parquet(path)


def _config(path: Path) -> RootConfig:
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="bench", files=[FileSource(alias="main", path=str(path))]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="metrics",
                dataset="bench",
                scope="each_column",
                columns={
                    "value1": ["column_mean", "column_min", "column_max"],
                    "value2": ["column_mean", "column_min", "column_max"],
                },
                table=["row_count"],
            )
        ],
    )


def _ensure_metrics() -> None:
    import heldtospec.metrics as _metrics  # noqa: F401
    from heldtospec.metrics import table_checks as _table_checks  # noqa: F401


def _run_steady(workload: Workload, data_dir: Path) -> float:
    _ensure_metrics()
    path = (
        _standard_path(workload.rows, data_dir)
        if workload.variant != "config"
        else None
    )
    operation = {
        "ingest": lambda: _steady_ingest(path, workload.rows),
        "metrics": lambda: _steady_metrics(path, workload.rows),
        "pipeline": lambda: _steady_pipeline(path),
        "config": lambda: _steady_config(data_dir),
    }[workload.variant]
    operation()
    durations = []
    for _ in range(workload.files or workload.rows):
        started = time.perf_counter()
        operation()
        durations.append(time.perf_counter() - started)
    return statistics.median(durations)


def _steady_ingest(path: Path | None, rows: int) -> None:
    assert path is not None
    result = load_source(FileSource(alias="steady", path=str(path))).collect()
    _expect(result.height == rows, f"steady ingest loaded {result.height} rows")


def _steady_metrics(path: Path | None, rows: int) -> None:
    assert path is not None
    from heldtospec.registry import get_metric_metadata

    frame = load_source(FileSource(alias="steady", path=str(path)))
    values = [
        get_metric_metadata(name).callable(frame.select(column))
        for name, column in (
            ("row_count", "id"),
            ("column_mean", "value1"),
            ("column_max", "value2"),
        )
    ]
    _expect(getattr(values[0], "value", values[0]) == rows, "steady row_count changed")
    _expect(
        all(getattr(value, "error", None) is None for value in values),
        "steady metric failed",
    )


def _steady_pipeline(path: Path | None) -> None:
    assert path is not None
    result = PipelineExecutor().execute(_config(path))
    _expect(
        result.status is ExecutionStatus.SUCCESS and result.metric_count == 7,
        "steady pipeline failed",
    )


def _steady_config(data_dir: Path) -> None:
    from heldtospec.config import ConfigLoader

    loaded = ConfigLoader().load_configs([data_dir / "extended_config.yaml"])
    _expect(len(loaded.analysis_tasks) == 1, "steady config task count changed")


def _prepare_control(workload: Workload, data_dir: Path) -> None:
    if workload.variant in {"cancellation", "timeout"}:
        _ensure_control_config(data_dir)
    elif workload.variant == "memory":
        return
    else:
        raise RuntimeError(f"unknown control workload: {workload.variant}")


def _ensure_control_config(data_dir: Path) -> None:
    config_path = data_dir / "extended_config.yaml"
    if config_path.exists():
        return
    source = _standard_path(10_000, data_dir)
    if not source.exists():
        _build_frame(10_000, seed=73).write_parquet(source)
    config_path.write_text(
        "sources:\n  - name: bench\n    files:\n"
        f"      - alias: main\n        path: {source}\n"
        "validate:\n  - name: count\n    dataset: bench\n"
        "    scope: table\n    default_metrics: [row_count]\n",
        encoding="utf-8",
    )


def _run_control(workload: Workload, data_dir: Path) -> float:
    if workload.variant == "memory":
        started = time.perf_counter()
        for _ in range(workload.rows):
            _expect(check_memory_available(0, buffer_mb=0), "memory preflight failed")
        return (time.perf_counter() - started) / workload.rows

    from heldtospec.config import ConfigLoader

    _ensure_metrics()
    config = ConfigLoader().load_configs([data_dir / "extended_config.yaml"])
    started = time.perf_counter()
    if workload.variant == "cancellation":
        token = CancellationToken()
        token.cancel()
        try:
            run_pipeline(config, cancellation_token=token)
        except OperationCancelledError:
            pass
        else:
            raise RuntimeError("cancelled pipeline did not stop")
    else:
        context = TimeoutContext(0.001, "benchmark")
        try:
            with context:
                time.sleep(0.002)
                run_pipeline(config, timeout_ctx=context)
        except TimeoutExpiredError:
            pass
        else:
            raise RuntimeError("expired timeout did not stop the pipeline")
    return time.perf_counter() - started


class _CountingHook(PipelineHook):
    def __init__(self) -> None:
        self.events = 0

    def on_pipeline_start(self, config: RootConfig) -> None:  # noqa: ARG002
        self.events += 1

    def on_pipeline_end(self, result) -> None:  # noqa: ANN001
        self.events += 1


def _run_e2e(workload: Workload, data_dir: Path) -> None:
    _ensure_metrics()
    with tempfile.TemporaryDirectory(prefix="heldtospec-e2e-") as temp:
        output_dir = Path(temp)
        config = _config(_standard_path(workload.rows, data_dir))
        config.outputs = [
            {"type": "json", "path": str(output_dir / "result.json")},
            {"type": "csv", "path": str(output_dir / "result.csv")},
        ]
        task = config.analysis_tasks[0]
        task.column_thresholds = {"value1": {"column_max": ThresholdRule(max=200)}}
        calls: list[int] = []
        action = ResultAction(
            name="benchmark_action",
            callback=lambda result: calls.append(len(result.results)),
        )
        result = run_pipeline(
            config,
            store_results=True,
            db_path=str(output_dir / "history.db"),
            result_actions=[action],
            execute_configured_outputs=True,
        )
        _expect(result.passed and calls, "end-to-end result action failed")
        _expect(
            all(
                (output_dir / name).is_file()
                for name in ("result.json", "result.csv", "history.db")
            ),
            "end-to-end output missing",
        )

        hook = _CountingHook()
        executor = PipelineExecutor()
        executor.hook_manager.register(hook)
        hook_result = executor.execute(config)
        _expect(
            hook_result.status is ExecutionStatus.SUCCESS and hook.events == 2,
            "hook lifecycle failed",
        )


def _cardinality_path(workload: Workload, data_dir: Path) -> Path:
    label = workload.variant or str(workload.columns)
    return data_dir / f"extended_cardinality_{workload.rows}_{label}.parquet"


def _prepare_cardinality(workload: Workload, data_dir: Path) -> None:
    path = _cardinality_path(workload, data_dir)
    if path.exists():
        return
    ids = pl.arange(0, workload.rows, eager=True)
    groups = (
        pl.when(pl.col("id") < int(workload.rows * 0.9))
        .then(0)
        .otherwise((pl.col("id") % max(1, workload.columns - 1)) + 1)
        if workload.variant == "skewed"
        else pl.col("id") % workload.columns
    )
    pl.DataFrame({"id": ids}).select(
        groups.alias("group"), (pl.col("id") % 1000).alias("value")
    ).write_parquet(path)


def _run_cardinality(workload: Workload, data_dir: Path) -> None:
    result = (
        load_source(
            FileSource(
                alias="cardinality", path=str(_cardinality_path(workload, data_dir))
            )
        )
        .group_by("group")
        .agg(pl.len().alias("count"), pl.col("value").mean().alias("mean"))
        .collect()
    )
    expected = (
        workload.columns
        if workload.variant != "skewed"
        else min(workload.columns, workload.rows - int(workload.rows * 0.9) + 1)
    )
    _expect(
        result.height == expected and result["count"].sum() == workload.rows,
        f"cardinality result shape={result.shape}",
    )


def _join_dir(workload: Workload, data_dir: Path) -> Path:
    return data_dir / f"extended_join_{workload.variant}_{workload.rows}"


def _prepare_join(workload: Workload, data_dir: Path) -> None:
    target = _join_dir(workload, data_dir)
    target.mkdir(parents=True, exist_ok=True)
    left = target / "left.parquet"
    if left.exists():
        return
    rows = workload.rows
    ids = pl.arange(0, rows, eager=True)
    if workload.variant == "one_to_one":
        left_key, right_rows, right_key = ids, rows, ids
    elif workload.variant in {"many_to_one", "multi_hop"}:
        left_key, right_rows = ids % max(1, rows // 10), max(1, rows // 10)
        right_key = pl.arange(0, right_rows, eager=True)
    elif workload.variant == "many_to_many":
        left_key, right_rows = ids % max(1, rows // 4), rows
        right_key = pl.arange(0, right_rows, eager=True) % max(1, rows // 4)
    elif workload.variant == "skewed":
        left_key = (
            pl.DataFrame({"id": ids})
            .select(
                pl.when(pl.col("id") < int(rows * 0.9))
                .then(0)
                .otherwise(pl.col("id"))
                .alias("key")
            )
            .to_series()
        )
        right_rows = rows
        right_key = pl.arange(0, right_rows, eager=True)
    else:  # outer
        left_key, right_rows = ids, rows
        right_key = pl.arange(rows // 2, rows + rows // 2, eager=True)
    pl.DataFrame({"key": left_key, "left_value": ids}).write_parquet(left)
    pl.DataFrame(
        {"key": right_key, "right_value": pl.arange(0, right_rows, eager=True)}
    ).write_parquet(target / "right.parquet")
    if workload.variant == "multi_hop":
        pl.DataFrame(
            {
                "key": pl.arange(0, right_rows, eager=True),
                "third_value": pl.arange(0, right_rows, eager=True) % 7,
            }
        ).write_parquet(target / "third.parquet")


def _run_join(workload: Workload, data_dir: Path) -> None:
    target = _join_dir(workload, data_dir)
    left = load_source(FileSource(alias="left", path=str(target / "left.parquet")))
    right = load_source(FileSource(alias="right", path=str(target / "right.parquet")))
    how = "full" if workload.variant == "outer" else "inner"
    result = left.join(right, on="key", how=how)
    if workload.variant == "multi_hop":
        third = load_source(
            FileSource(alias="third", path=str(target / "third.parquet"))
        )
        result = result.join(third, on="key", how="inner")
    collected = result.select(pl.len()).collect().item()
    expected = {
        "one_to_one": workload.rows,
        "many_to_one": workload.rows,
        "many_to_many": workload.rows * 4,
        "skewed": int(workload.rows * 0.9) + (workload.rows - int(workload.rows * 0.9)),
        "outer": workload.rows + workload.rows // 2,
        "multi_hop": workload.rows,
    }[workload.variant]
    _expect(
        collected == expected,
        f"{workload.variant} join returned {collected}, expected {expected}",
    )


def _wide_path(workload: Workload, data_dir: Path) -> Path:
    return data_dir / f"extended_wide_{workload.rows}x{workload.columns}.parquet"


def _prepare_wide(workload: Workload, data_dir: Path) -> None:
    path = _wide_path(workload, data_dir)
    if not path.exists():
        pl.DataFrame(
            {
                f"c{i}": pl.arange(0, workload.rows, eager=True) + i
                for i in range(workload.columns)
            }
        ).write_parquet(path)


def _run_wide(workload: Workload, data_dir: Path) -> None:
    frame = load_source(
        FileSource(alias="wide", path=str(_wide_path(workload, data_dir)))
    )
    result = frame.select(pl.all().sum()).collect()
    _expect(result.shape == (1, workload.columns), f"wide result shape={result.shape}")


def _files_dir(workload: Workload, data_dir: Path) -> Path:
    return data_dir / f"extended_files_{workload.files}x{workload.rows}"


def _prepare_files(workload: Workload, data_dir: Path) -> None:
    target = _files_dir(workload, data_dir)
    target.mkdir(parents=True, exist_ok=True)
    for index in range(workload.files):
        path = target / f"part_{index:05d}.parquet"
        if not path.exists():
            pl.DataFrame(
                {"id": range(index * workload.rows, (index + 1) * workload.rows)}
            ).write_parquet(path)


def _run_files(workload: Workload, data_dir: Path) -> None:
    result = (
        load_source(
            FileSource(
                alias="files", path=str(_files_dir(workload, data_dir) / "*.parquet")
            )
        )
        .select(pl.len())
        .collect()
        .item()
    )
    _expect(
        result == workload.rows * workload.files,
        f"small-file workload loaded {result} rows",
    )


def _run_concurrency(workload: Workload, data_dir: Path) -> None:
    _ensure_metrics()
    config = _config(_standard_path(workload.rows, data_dir))

    def execute() -> int:
        result = PipelineExecutor().execute(config)
        _expect(result.status is ExecutionStatus.SUCCESS, "concurrent pipeline failed")
        return result.metric_count

    with ThreadPoolExecutor(max_workers=workload.columns) as executor:
        counts = list(executor.map(lambda _: execute(), range(workload.files)))
    _expect(counts == [7] * workload.files, f"concurrent metric counts={counts}")


def _difficult_path(workload: Workload, data_dir: Path) -> Path:
    suffix = "json" if workload.variant == "nested_json" else "parquet"
    return data_dir / f"extended_difficult_{workload.variant}_{workload.rows}.{suffix}"


def _prepare_difficult(workload: Workload, data_dir: Path) -> None:
    path = _difficult_path(workload, data_dir)
    if path.exists():
        return
    ids = pl.arange(0, workload.rows, eager=True)
    if workload.variant == "nested_json":
        pl.DataFrame(
            {
                "id": range(workload.rows),
                "payload": [
                    json.dumps(
                        {"category": index % 100, "label": f"naïve-東京-{index}"},
                        ensure_ascii=False,
                    )
                    for index in range(workload.rows)
                ],
            }
        ).write_json(path)
    else:
        pl.DataFrame({"id": ids}).with_columns(
            pl.when(pl.col("id") % 10 < 8)
            .then(None)
            .otherwise(pl.col("id"))
            .alias("mostly_null"),
            (pl.lit("λ-東京-🙂-") + pl.col("id").cast(pl.String)).alias("unicode"),
            (pl.lit("x" * 1_000) + pl.col("id").cast(pl.String)).alias("long_text"),
            (pl.col("id") % 50_000)
            .cast(pl.String)
            .cast(pl.Categorical)
            .alias("category"),
        ).write_parquet(path)


def _run_difficult(workload: Workload, data_dir: Path) -> None:
    source = FileSource(
        alias="difficult",
        path=str(_difficult_path(workload, data_dir)),
        json_prefix="item" if workload.variant == "nested_json" else None,
        json_columns_to_normalize=["payload"]
        if workload.variant == "nested_json"
        else None,
    )
    result = load_source(source).collect()
    required = (
        {"id", "category", "label"}
        if workload.variant == "nested_json"
        else {"id", "mostly_null", "unicode", "long_text", "category"}
    )
    _expect(
        result.height == workload.rows and required <= set(result.columns),
        f"difficult data shape={result.shape}, columns={result.columns}",
    )


def _connector_path(workload: Workload, data_dir: Path) -> Path:
    suffix = {"sqlite": "sqlite", "duckdb": "duckdb", "streaming_json": "json"}[
        workload.variant
    ]
    return data_dir / f"extended_connector_{workload.rows}.{suffix}"


def _prepare_connector(workload: Workload, data_dir: Path) -> None:
    if workload.variant in {"postgres", "s3"}:
        return
    path = _connector_path(workload, data_dir)
    if path.exists():
        return
    frame = _build_frame(workload.rows, seed=91)
    if workload.variant == "sqlite":
        connection = sqlite3.connect(path)
        try:
            connection.execute(
                "CREATE TABLE records (id INTEGER, value1 INTEGER, name TEXT)"
            )
            connection.executemany(
                "INSERT INTO records VALUES (?, ?, ?)",
                frame.select("id", "value1", "name").iter_rows(),
            )
            connection.commit()
        finally:
            connection.close()
    elif workload.variant == "duckdb":
        try:
            import duckdb
        except ImportError as error:  # pragma: no cover - connector job installs it
            raise RuntimeError(
                "DuckDB benchmark requires heldtospec[duckdb]"
            ) from error
        connection = duckdb.connect(str(path))
        try:
            connection.register("source_frame", frame.to_arrow())
            connection.execute(
                "CREATE TABLE records AS SELECT id, value1, name FROM source_frame"
            )
        finally:
            connection.close()
    else:
        frame.write_json(path)


def _run_connector(workload: Workload, data_dir: Path) -> None:
    if workload.variant in {"sqlite", "duckdb"}:
        source = FileSource(
            alias=workload.variant,
            path=str(_connector_path(workload, data_dir)),
            table="records",
        )
        expected = workload.rows
    elif workload.variant == "streaming_json":
        source = FileSource(
            alias="streaming",
            path=str(_connector_path(workload, data_dir)),
            json_prefix="item",
        )
        expected = workload.rows
    elif workload.variant == "postgres":
        uri = _required_env("HELDTOSPEC_BENCH_POSTGRES_URI")
        source = DatabaseSource(
            alias="postgres",
            connection_uri=uri,
            query=os.getenv(
                "HELDTOSPEC_BENCH_POSTGRES_QUERY", "SELECT * FROM benchmark_data"
            ),
        )
        expected = int(_required_env("HELDTOSPEC_BENCH_POSTGRES_ROWS"))
    else:
        source = FileSource(alias="s3", path=_required_env("HELDTOSPEC_BENCH_S3_URI"))
        expected = int(_required_env("HELDTOSPEC_BENCH_S3_ROWS"))
    actual = load_source(source).select(pl.len()).collect().item()
    _expect(
        actual == expected,
        f"{workload.variant} connector loaded {actual}, expected {expected}",
    )


def _run_scale(workload: Workload, data_dir: Path) -> None:
    if workload.variant == "ingest":
        _steady_ingest(_standard_path(workload.rows, data_dir), workload.rows)
    else:
        _ensure_metrics()
        _steady_metrics(_standard_path(workload.rows, data_dir), workload.rows)


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} must be set for the external connector benchmark")
    return value


def _expect(condition: bool, detail: str) -> None:
    if not condition:
        raise RuntimeError(detail)
