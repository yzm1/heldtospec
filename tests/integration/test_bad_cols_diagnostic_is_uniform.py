"""One `cols:` typo, every format, one answer.

The loaders are ten implementations of one contract, so the honest test is the
sweep rather than ten separate cases: write the same two-column table in every
format heldtospec can read, ask each for a column that is not there, and require
the same diagnostic. Nine formats gave it. `.json` pruned inside its own
reader, so `ingest/core.py` never saw the file's real schema and polars'
wording reached the user instead:

    .csv   -> Alias 'a': requested column(s) not present in d.csv: 'nmae'
              (did you mean 'name'?). Available: id, name
    .json  -> Error processing JSON file d.json: unable to find column "nmae"
"""

import polars as pl
import pytest

from heldtospec.config import FileSource
from heldtospec.errors import DataIngestError
from heldtospec.ingest import load_source

FRAME = pl.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})

WRITERS = {
    "csv": lambda p: FRAME.write_csv(p),
    "tsv": lambda p: FRAME.write_csv(p, separator="\t"),
    "parquet": lambda p: FRAME.write_parquet(p),
    "jsonl": lambda p: FRAME.write_ndjson(p),
    "json": lambda p: FRAME.write_json(p),
    "arrow": lambda p: FRAME.write_ipc(p),
    "avro": lambda p: FRAME.write_avro(p),
    "yaml": lambda p: p.write_text(
        "- id: 1\n  name: a\n- id: 2\n  name: b\n- id: 3\n  name: c\n"
    ),
}


@pytest.fixture(params=sorted(WRITERS))
def source_file(request, tmp_path):
    path = tmp_path / f"d.{request.param}"
    WRITERS[request.param](path)
    return path


def test_every_format_names_the_alias_the_miss_and_the_alternatives(source_file):
    with pytest.raises(DataIngestError) as excinfo:
        load_source(
            FileSource(alias="orders", path=str(source_file), cols=["nmae"])
        ).collect()

    message = str(excinfo.value)
    assert "orders" in message, message
    assert "nmae" in message, message
    # The near miss is the whole point of the diagnostic.
    assert "did you mean 'name'" in message, message
    # And what the file actually holds, so the fix needs no second run.
    assert "id, name" in message, message


def test_a_valid_selection_is_untouched(source_file):
    """The sweep must not pass by rejecting everything."""
    frame = load_source(
        FileSource(alias="orders", path=str(source_file), cols=["name"])
    )
    assert list(frame.collect_schema().names()) == ["name"]
    assert frame.collect().height == 3
