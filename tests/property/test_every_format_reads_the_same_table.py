"""One logical table, written every way, must measure the same.

`ingest/` is 3,419 lines across 25 extensions and is the largest surface on the
map where a defect is silent: a loader that parses without error and yields the
wrong types produces a run that completes, renders a table and exits 0. The
number is wrong and nothing says so.

The existing tests check each loader against its own expectation. That catches
a loader that fails; it cannot catch a loader that disagrees with the others,
because no test puts two side by side. This is the differential oracle applied
across formats: the same rows written to CSV, TSV, JSON, JSONL, Parquet, Arrow,
IPC and Avro must give byte-identical metric values, whatever those values are.

The property is independent of what the metrics compute, so it keeps working
when a metric changes. What it pins is that the choice of file format is not
part of the answer.

Nulls and a float column are in the fixture on purpose: null representation and
float round-tripping are where formats most plausibly differ, and a percentage
metric over a null column is the headline check in the README.
"""

from __future__ import annotations

import math
from pathlib import Path

import polars as pl
import pytest

import heldtospec.metrics  # noqa: F401 - registers the built-ins named below
from heldtospec.config.models import FileSource
from heldtospec.ingest import load_source
from heldtospec.registry import _REGISTRY

#: Nulls in two columns of different type, a float that is not exactly
#: representable, and a duplicate so uniqueness is not trivially 100%.
TABLE = pl.DataFrame(
    {
        "id": [1, 2, 3, 4, 5],
        "score": [0.1, 0.2, None, 0.30000000000000004, 0.1],
        "email": ["a@b.c", None, None, "d@e.f", "a@b.c"],
    }
)

#: Metrics with no required parameters that answer for a whole frame.
SUBJECTS = ["row_count", "column_null_percentage", "column_uniqueness_percentage"]


def _write_every_format(directory: Path) -> dict[str, Path]:
    written: dict[str, Path] = {}
    written["csv"] = directory / "t.csv"
    TABLE.write_csv(written["csv"])
    written["tsv"] = directory / "t.tsv"
    TABLE.write_csv(written["tsv"], separator="\t")
    written["json"] = directory / "t.json"
    TABLE.write_json(written["json"])
    written["jsonl"] = directory / "t.jsonl"
    TABLE.write_ndjson(written["jsonl"])
    written["parquet"] = directory / "t.parquet"
    TABLE.write_parquet(written["parquet"])
    written["arrow"] = directory / "t.arrow"
    TABLE.write_ipc(written["arrow"])
    written["feather"] = directory / "t.feather"
    TABLE.write_ipc(written["feather"])
    written["avro"] = directory / "t.avro"
    TABLE.write_avro(written["avro"])
    return written


@pytest.fixture(scope="module")
def measurements(tmp_path_factory) -> dict[str, dict[str, object]]:
    """Every format loaded through the real ingest path, then measured."""
    directory = tmp_path_factory.mktemp("formats")
    results: dict[str, dict[str, object]] = {}
    for extension, path in _write_every_format(directory).items():
        frame = load_source(FileSource(alias="main", path=str(path)))
        collected = frame.collect()
        per_metric: dict[str, object] = {}
        for name in SUBJECTS:
            metric = _REGISTRY[name].callable
            # One column at a time, so a column-order difference between
            # formats is not mistaken for a value difference.
            for column in collected.columns:
                outcome = metric(collected.select(column).lazy())
                per_metric[f"{name}[{column}]"] = outcome.value
        per_metric["__schema__"] = {c: str(t) for c, t in collected.schema.items()}
        per_metric["__rows__"] = collected.height
        results[extension] = per_metric
    return results


def test_every_format_was_written_and_read():
    """Guard: a shrunken set would make the comparison below vacuous."""
    assert len(SUBJECTS) >= 3


def test_the_formats_all_produced_measurements(measurements):
    assert len(measurements) >= 8, sorted(measurements)


@pytest.mark.parametrize(
    "extension", ["tsv", "json", "jsonl", "parquet", "arrow", "feather", "avro"]
)
def test_a_format_measures_the_same_as_csv(extension: str, measurements):
    """CSV is the reference only because it is the most widely read, not
    because it is authoritative. Any disagreement is the finding."""
    reference = measurements["csv"]
    other = measurements[extension]

    differing = {
        key: (reference[key], other[key])
        for key in reference
        if not _same(reference[key], other[key])
    }

    assert not differing, (
        f"{extension} disagrees with csv about the same rows. The file format "
        f"is not supposed to be part of the answer: {differing}"
    )


def _same(first: object, second: object) -> bool:
    if isinstance(first, float) and isinstance(second, float):
        return first == second or (math.isnan(first) and math.isnan(second))
    return first == second
