"""Deterministic, correctness-checked workloads for automated benchmarks."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree

import polars as pl
import yaml
from generate_test_data import _build_frame, _write

from heldtospec.config import (
    AnalysisTask,
    ConfigLoader,
    DataSourceDefinition,
    FileSource,
    JoinRule,
    ParameterizedMetric,
    RootConfig,
)
from heldtospec.dag import build_dataset
from heldtospec.ingest import load_source
from heldtospec.results import ExecutionStatus
from heldtospec.sampling import SamplingConfig, SamplingStrategy

Profile = Literal["pr", "nightly", "connectors", "external"]


@dataclass(frozen=True)
class Workload:
    """A stable benchmark case and the parameters needed to reproduce it."""

    name: str
    kind: str
    rows: int = 0
    variant: str = ""
    files: int = 0
    columns: int = 0


PR_WORKLOADS = (
    Workload("ingest_csv_10000", "ingest", 10_000, "csv"),
    Workload("ingest_csv_100000", "ingest", 100_000, "csv"),
    Workload("ingest_parquet_10000", "ingest", 10_000, "parquet"),
    Workload("ingest_parquet_100000", "ingest", 100_000, "parquet"),
    Workload("metrics_bundle_100000", "metrics", 100_000),
    Workload("pipeline_sequential_100000", "pipeline", 100_000, "sequential"),
    Workload("pipeline_batched_100000", "pipeline", 100_000, "batched"),
    Workload("sampling_full_100000", "sampling", 100_000, "full"),
    Workload("sampling_head_100000", "sampling", 100_000, "head"),
    Workload("sampling_random_100000", "sampling", 100_000, "random"),
    Workload("join_inner_100000", "join", 100_000),
    Workload("glob_parquet_20x5000", "glob", 5_000, files=20),
    Workload("projection_all_100000x20", "projection", 100_000, "all", columns=20),
    Workload("projection_one_100000x20", "projection", 100_000, "one", columns=20),
    Workload("config_load_25", "config", 25),
    Workload("metric_plugin_discovery", "plugins"),
)

NIGHTLY_WORKLOADS = (
    Workload("format_arrow_100000", "format", 100_000, "arrow"),
    Workload("format_jsonl_100000", "format", 100_000, "jsonl"),
    Workload("format_tsv_100000", "format", 100_000, "tsv"),
    Workload("format_avro_50000", "format", 50_000, "avro"),
    Workload("format_xlsx_5000", "format", 5_000, "xlsx"),
    Workload("format_xml_5000", "format", 5_000, "xml"),
    Workload("format_toml_5000", "format", 5_000, "toml"),
    Workload("sink_parquet_eager_500000", "sink", 500_000, "parquet_eager"),
    Workload("sink_parquet_lazy_500000", "sink", 500_000, "parquet_lazy"),
    Workload("sink_csv_eager_500000", "sink", 500_000, "csv_eager"),
    Workload("sink_csv_lazy_500000", "sink", 500_000, "csv_lazy"),
    Workload("grouped_1brc_1000000", "grouped", 1_000_000),
)


def workloads_for_profile(profile: Profile) -> tuple[Workload, ...]:
    """Return the stable workload contract for an automation profile."""
    from extended_workloads import workloads_for_profile as extended_workloads

    base = (
        PR_WORKLOADS
        if profile == "pr"
        else NIGHTLY_WORKLOADS
        if profile == "nightly"
        else ()
    )
    return base + extended_workloads(profile)


def workload_by_name(name: str) -> Workload:
    """Resolve a worker name across every automation profile."""
    profiles: tuple[Profile, ...] = ("pr", "nightly", "connectors", "external")
    matches = [
        item
        for profile in profiles
        for item in workloads_for_profile(profile)
        if item.name == name
    ]
    if len(matches) != 1:
        raise ValueError(f"unknown or duplicate benchmark workload: {name}")
    return matches[0]


def prepare_workload(workload: Workload, data_dir: Path) -> None:
    """Generate deterministic input outside the measured child process."""
    data_dir.mkdir(parents=True, exist_ok=True)
    if workload.kind in {"ingest", "metrics", "pipeline", "sampling", "sink"}:
        fmt = workload.variant if workload.kind == "ingest" else "parquet"
        _ensure_standard(workload.rows, fmt, data_dir)
    elif workload.kind == "format":
        _ensure_format(workload.rows, workload.variant, data_dir)
    elif workload.kind == "join":
        _ensure_join(workload.rows, data_dir)
    elif workload.kind == "glob":
        _ensure_glob(workload.rows, workload.files, data_dir)
    elif workload.kind == "projection":
        _ensure_wide(workload.rows, workload.columns, data_dir)
    elif workload.kind == "config":
        _ensure_config(data_dir)
    elif workload.kind == "grouped":
        _ensure_grouped(workload.rows, data_dir)
    elif workload.kind == "plugins":
        # Discovery has no generated input; keeping it in the preparation
        # dispatcher prevents legacy workloads from falling through to the
        # extended benchmark module.
        return
    else:
        from extended_workloads import prepare_workload as prepare_extended

        prepare_extended(workload, data_dir)


def execute_workload(workload: Workload, data_dir: Path) -> float | None:
    """Execute one workload, returning an optional internal duration."""
    handlers = {
        "ingest": _run_ingest,
        "format": _run_ingest,
        "metrics": _run_metrics,
        "pipeline": _run_pipeline,
        "sampling": _run_sampling,
        "join": _run_join,
        "glob": _run_glob,
        "projection": _run_projection,
        "config": _run_config,
        "plugins": _run_plugins,
        "sink": _run_sink,
        "grouped": _run_grouped,
    }
    if workload.kind in handlers:
        handlers[workload.kind](workload, data_dir)
        return None

    from extended_workloads import execute_workload as execute_extended

    return execute_extended(workload, data_dir)


def _standard_path(rows: int, fmt: str, data_dir: Path) -> Path:
    return data_dir / f"automated_{rows}.{fmt}"


def _ensure_standard(rows: int, fmt: str, data_dir: Path) -> Path:
    path = _standard_path(rows, fmt, data_dir)
    if not path.exists():
        _write(_build_frame(rows, seed=42), path, fmt)
    return path


def _format_path(rows: int, fmt: str, data_dir: Path) -> Path:
    return data_dir / f"automated_format_v2_{rows}.{fmt}"


def _ensure_format(rows: int, fmt: str, data_dir: Path) -> Path:
    path = _format_path(rows, fmt, data_dir)
    if path.exists():
        return path
    frame = _build_frame(rows, seed=42)
    writers = {
        "arrow": lambda: frame.write_ipc(path),
        "jsonl": lambda: frame.write_ndjson(path),
        "tsv": lambda: frame.write_csv(path, separator="\t"),
        "avro": lambda: _write_avro(frame, path),
        "xlsx": lambda: _write_xlsx(frame, path),
        "xml": lambda: _write_xml(frame, path),
        "toml": lambda: _write_toml(frame, path),
    }
    try:
        writers[fmt]()
    except KeyError as exc:
        raise RuntimeError(f"unsupported generated format: {fmt}") from exc
    return path


def _write_avro(frame: pl.DataFrame, path: Path) -> None:
    try:
        import fastavro
    except ImportError as exc:  # pragma: no cover - nightly installs it
        raise RuntimeError("Avro benchmark generation requires fastavro") from exc
    schema = {
        "type": "record",
        "name": "benchmark",
        "fields": [
            {"name": "id", "type": "long"},
            {"name": "group", "type": "string"},
            {"name": "value1", "type": "long"},
            {"name": "value2", "type": "long"},
            {"name": "name", "type": ["null", "string"]},
            {"name": "text", "type": "string"},
        ],
    }
    with path.open("wb") as stream:
        fastavro.writer(stream, schema, frame.to_dicts())


def _write_xlsx(frame: pl.DataFrame, path: Path) -> None:
    try:
        from openpyxl import Workbook
    except ImportError as exc:  # pragma: no cover - nightly installs it
        raise RuntimeError("Excel benchmark generation requires openpyxl") from exc
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("data")
    sheet.append(frame.columns)
    for row in frame.iter_rows():
        sheet.append(row)
    workbook.save(path)


def _write_xml(frame: pl.DataFrame, path: Path) -> None:
    root = ElementTree.Element("records")
    for values in frame.iter_rows(named=True):
        record = ElementTree.SubElement(root, "record")
        for key, value in values.items():
            node = ElementTree.SubElement(record, key)
            # An empty XML element is decoded as an empty struct by the XML
            # loader. Keep a scalar placeholder so every generated row has a
            # stable schema; this benchmark checks ingestion, not null fidelity.
            node.text = "__null__" if value is None else str(value)
    ElementTree.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _write_toml(frame: pl.DataFrame, path: Path) -> None:
    lines: list[str] = []
    for values in frame.iter_rows(named=True):
        lines.append("[[records]]")
        for key, value in values.items():
            # TOML has no null literal. A scalar placeholder keeps the array of
            # tables rectangular and therefore suitable for ingestion timing.
            value = "__null__" if value is None else value
            encoded = json.dumps(value) if isinstance(value, str) else str(value)
            lines.append(f"{key} = {encoded}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _source_for_format(path: Path, fmt: str) -> FileSource:
    options: dict[str, object] = {}
    if fmt == "toml":
        options["data_path"] = "records"
    elif fmt == "xml":
        options["xpath"] = "//record"
    return FileSource(path=str(path), alias="bench_source", **options)


def _run_ingest(workload: Workload, data_dir: Path) -> None:
    fmt = workload.variant
    path = (
        _format_path(workload.rows, fmt, data_dir)
        if workload.kind == "format"
        else _standard_path(workload.rows, fmt, data_dir)
    )
    result = load_source(_source_for_format(path, fmt)).collect()
    _expect(result.height == workload.rows, workload, f"loaded {result.height} rows")


def _run_metrics(workload: Workload, data_dir: Path) -> None:
    import heldtospec.metrics as _metrics  # noqa: F401 - registers built-ins
    from heldtospec.registry import get_metric_metadata

    frame = load_source(
        FileSource(
            path=str(_standard_path(workload.rows, "parquet", data_dir)),
            alias="metrics",
        )
    )
    checks = (
        ("row_count", "id", workload.rows),
        ("column_mean", "value1", None),
        ("column_max", "value2", None),
        ("column_null_percentage", "name", None),
    )
    for name, column, expected in checks:
        result = get_metric_metadata(name).callable(frame.select(column))
        error = getattr(result, "error", None)
        value = getattr(result, "value", result)
        _expect(not error and value is not None, workload, f"{name} failed: {error}")
        if expected is not None:
            _expect(value == expected, workload, f"{name} returned {value}")


def _pipeline_config(path: Path) -> RootConfig:
    metrics = [
        "column_mean",
        "column_max",
        "column_min",
        "column_stddev",
        "column_null_percentage",
        ParameterizedMetric(name="column_percentile", parameters={"p": 50}),
        "column_median",
    ]
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="bench_source", files=[FileSource(path=str(path), alias="main")]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="bench_task",
                dataset="bench_source",
                scope="each_column",
                columns={"value1": metrics, "value2": metrics},
                table=["row_count"],
            )
        ],
    )


def _run_pipeline(workload: Workload, data_dir: Path) -> None:
    import heldtospec.metrics as _metrics  # noqa: F401 - registers built-ins
    from heldtospec.metrics import table_checks as _table_checks  # noqa: F401
    from heldtospec.pipeline_executor import PipelineExecutor

    path = _standard_path(workload.rows, "parquet", data_dir)
    result = PipelineExecutor(batch_metrics=workload.variant == "batched").execute(
        _pipeline_config(path)
    )
    _expect(
        result.status is ExecutionStatus.SUCCESS, workload, f"status={result.status}"
    )
    _expect(result.metric_count == 15, workload, f"metric_count={result.metric_count}")


def _sampling_config(path: Path) -> RootConfig:
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="bench_source", files=[FileSource(path=str(path), alias="main")]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="bench_task",
                dataset="bench_source",
                scope="table",
                default_metrics=["row_count"],
            )
        ],
    )


def _run_sampling(workload: Workload, data_dir: Path) -> None:
    import heldtospec.metrics as _metrics  # noqa: F401 - registers built-ins
    from heldtospec.pipeline_executor import PipelineExecutor

    size = min(10_000, workload.rows)
    settings = {
        "full": SamplingConfig(enabled=False),
        "head": SamplingConfig(enabled=True, strategy=SamplingStrategy.HEAD, size=size),
        "random": SamplingConfig(
            enabled=True, strategy=SamplingStrategy.RANDOM, size=size, seed=42
        ),
    }
    result = PipelineExecutor().execute(
        _sampling_config(_standard_path(workload.rows, "parquet", data_dir)),
        sampling_config=settings[workload.variant],
    )
    expected = workload.rows if workload.variant == "full" else size
    values = [
        record["value"]
        for task in result.tasks
        for record in task.records
        if record.get("metric") == "row_count"
    ]
    _expect(
        result.status is ExecutionStatus.SUCCESS, workload, f"status={result.status}"
    )
    _expect(values == [expected], workload, f"row_count values={values}")


def _join_paths(rows: int, data_dir: Path) -> tuple[Path, Path]:
    return (
        data_dir / f"automated_join_left_{rows}.parquet",
        data_dir / f"automated_join_right_{rows}.parquet",
    )


def _ensure_join(rows: int, data_dir: Path) -> None:
    left, right = _join_paths(rows, data_dir)
    if not left.exists():
        pl.DataFrame(
            {
                "id": pl.arange(0, rows, eager=True),
                "left_value": pl.arange(0, rows, eager=True) % 11,
            }
        ).write_parquet(left)
    if not right.exists():
        pl.DataFrame(
            {
                "id": pl.arange(0, rows, eager=True),
                "right_value": pl.arange(0, rows, eager=True) % 17,
            }
        ).write_parquet(right)


def _run_join(workload: Workload, data_dir: Path) -> None:
    left, right = _join_paths(workload.rows, data_dir)
    dataset = DataSourceDefinition(
        name="joined",
        files=[
            FileSource(path=str(left), alias="left"),
            FileSource(path=str(right), alias="right"),
        ],
        join=[JoinRule(left="left.id", right="right.id", how="inner")],
    )
    result = build_dataset(dataset).collect()
    _expect(result.shape == (workload.rows, 3), workload, f"shape={result.shape}")


def _glob_dir(rows: int, files: int, data_dir: Path) -> Path:
    return data_dir / f"automated_glob_{files}x{rows}"


def _ensure_glob(rows: int, files: int, data_dir: Path) -> None:
    target = _glob_dir(rows, files, data_dir)
    target.mkdir(parents=True, exist_ok=True)
    for index in range(files):
        path = target / f"part_{index:03d}.parquet"
        if not path.exists():
            pl.DataFrame(
                {
                    "id": pl.arange(index * rows, (index + 1) * rows, eager=True),
                    "value": pl.arange(0, rows, eager=True) % 101,
                }
            ).write_parquet(path)


def _run_glob(workload: Workload, data_dir: Path) -> None:
    pattern = _glob_dir(workload.rows, workload.files, data_dir) / "*.parquet"
    result = load_source(FileSource(path=str(pattern), alias="glob")).collect()
    expected = workload.rows * workload.files
    _expect(result.height == expected, workload, f"loaded {result.height} rows")


def _wide_path(rows: int, columns: int, data_dir: Path) -> Path:
    return data_dir / f"automated_wide_{rows}x{columns}.parquet"


def _ensure_wide(rows: int, columns: int, data_dir: Path) -> None:
    path = _wide_path(rows, columns, data_dir)
    if not path.exists():
        pl.DataFrame(
            {
                f"col_{index}": pl.arange(0, rows, eager=True) + index
                for index in range(columns)
            }
        ).write_parquet(path)


def _run_projection(workload: Workload, data_dir: Path) -> None:
    columns: list[str] | Literal["All"] = (
        ["col_0"] if workload.variant == "one" else "All"
    )
    frame = load_source(
        FileSource(
            path=str(_wide_path(workload.rows, workload.columns, data_dir)),
            alias="wide",
            cols=columns,
        )
    )
    result = frame.select(pl.all().sum()).collect()
    expected_width = 1 if workload.variant == "one" else workload.columns
    _expect(result.shape == (1, expected_width), workload, f"shape={result.shape}")


def _config_path(data_dir: Path) -> Path:
    return data_dir / "automated_config.yaml"


def _ensure_config(data_dir: Path) -> None:
    payload = {
        "sources": [
            {
                "name": "bench_source",
                "files": [{"alias": "main", "path": "placeholder.parquet"}],
            }
        ],
        "validate": [
            {
                "name": "bench_task",
                "dataset": "bench_source",
                "scope": "table",
                "default_metrics": ["row_count"],
            }
        ],
    }
    _config_path(data_dir).write_text(
        yaml.safe_dump(payload, sort_keys=True), encoding="utf-8"
    )


def _run_config(workload: Workload, data_dir: Path) -> None:
    loader = ConfigLoader()
    for _ in range(workload.rows):
        result = loader.load_configs([_config_path(data_dir)])
        _expect(len(result.data_sources) == 1, workload, "source count changed")
        _expect(len(result.analysis_tasks) == 1, workload, "task count changed")


def _run_plugins(workload: Workload, data_dir: Path) -> None:  # noqa: ARG001
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metrics

    discover_and_load_all_metrics()
    count = len(get_all_metrics())
    _expect(count >= 50, workload, f"only {count} metrics discovered")


def _run_sink(workload: Workload, data_dir: Path) -> None:
    source = pl.scan_parquet(_standard_path(workload.rows, "parquet", data_dir))
    fmt, mode = workload.variant.split("_", 1)
    with tempfile.TemporaryDirectory(prefix="heldtospec-benchmark-") as temp_dir:
        output = Path(temp_dir) / f"output.{fmt}"
        if mode == "eager":
            frame = source.collect()
            if fmt == "parquet":
                frame.write_parquet(output)
            else:
                frame.write_csv(output)
        elif fmt == "parquet":
            source.sink_parquet(output)
        else:
            source.sink_csv(output)
        scanner = pl.scan_parquet(output) if fmt == "parquet" else pl.scan_csv(output)
        actual = scanner.select(pl.len()).collect().item()
        _expect(actual == workload.rows, workload, f"wrote {actual} rows")


def _grouped_path(rows: int, data_dir: Path) -> Path:
    return data_dir / f"automated_1brc_{rows}.parquet"


def _ensure_grouped(rows: int, data_dir: Path) -> None:
    path = _grouped_path(rows, data_dir)
    if not path.exists():
        ids = pl.arange(0, rows, eager=True)
        pl.DataFrame({"id": ids}).select(
            (
                pl.lit("station_") + (pl.col("id") % 100).cast(pl.String).str.zfill(3)
            ).alias("station_name"),
            (((pl.col("id") * 37) % 1999) / 10 - 99.9).alias("temperature"),
        ).write_parquet(path)


def _run_grouped(workload: Workload, data_dir: Path) -> None:
    frame = load_source(
        FileSource(path=str(_grouped_path(workload.rows, data_dir)), alias="weather")
    )
    result = (
        frame.group_by("station_name")
        .agg(
            pl.min("temperature").alias("min_temp"),
            pl.mean("temperature").alias("mean_temp"),
            pl.max("temperature").alias("max_temp"),
        )
        .sort("station_name")
        .collect(engine="streaming")
    )
    ordered = (
        result.select(
            pl.col("min_temp") <= pl.col("mean_temp"),
            pl.col("mean_temp") <= pl.col("max_temp"),
        )
        .to_numpy()
        .all()
    )
    _expect(
        result.height == 100 and bool(ordered),
        workload,
        f"invalid grouped result shape={result.shape}",
    )


def _expect(condition: bool, workload: Workload, detail: str) -> None:
    if not condition:
        raise RuntimeError(f"{workload.name} correctness check failed: {detail}")


def worker_environment() -> None:
    """Keep benchmark workers quiet and deterministic where possible."""
    os.environ.setdefault("POLARS_MAX_THREADS", "1")
    import logging

    logging.getLogger("heldtospec").setLevel(logging.ERROR)
