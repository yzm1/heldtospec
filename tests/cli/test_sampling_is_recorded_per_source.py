"""Source-level sampling reaches the result, with the alias that produced it.

`_record_sampling` exists because a sampled run and a full run were
indistinguishable: on 10,000 clean rows followed by 5 bad ones, the full run
exited 3 and `--sample --sample-size 100` exited 0 with `"passed": true`,
saying nothing about having seen 1% of the data.

Four operator mutants lived in it, all reachable only from a config that
samples *per source* rather than for the whole run:

    for source in getattr(config, "data_sources", None) or []:
    for entry in getattr(source, "files", None) or []:
        alias = getattr(entry, "alias", None) or "?"
    if run is None and not per_source:
        return

Each `or` is a default for something absent, and `and` inverts that: a
populated `data_sources` becomes `[]` so the loop never runs, a real alias
becomes `"?"` so every source is keyed the same, and the early return fires
whenever run-level sampling is off -- discarding per-source records entirely.
Every existing test set sampling for the whole run, where `run` is not None and
the per-source dict stays empty, so all four spellings agreed.
"""

from __future__ import annotations

import polars as pl

from heldtospec.api import ValidationResult
from heldtospec.cli.runner import _record_sampling
from heldtospec.config import RootConfig
from heldtospec.errors import ExitCode

CONFIG = RootConfig.model_validate(
    {
        "sources": [
            {
                "name": "users",
                "files": [
                    {
                        "alias": "main",
                        "path": "data.csv",
                        "sampling": {"enabled": True, "strategy": "head", "size": 100},
                    }
                ],
            }
        ],
        "validate": [
            {
                "name": "t",
                "dataset": "users",
                "scope": "table",
                "checks": ["row_count"],
            }
        ],
    }
)


def _result() -> ValidationResult:
    return ValidationResult(
        results=pl.DataFrame({"metric": ["row_count"], "value": [3.0]}),
        exit_code=ExitCode.SUCCESS,
    )


def test_a_source_that_samples_is_recorded_without_run_level_sampling():
    """`run` is None here, and the record must survive anyway."""
    result = _result()

    _record_sampling(result, None, CONFIG)

    sampling = result.metadata.get("sampling")
    assert sampling is not None, (
        "a source sampled 100 rows and the result says nothing about it"
    )
    assert sampling["run"] is None
    assert sampling["sources"] == {
        "users.main": {
            "strategy": "head",
            "size": 100,
            "seed": 42,
            "stratify_col": None,
        }
    }, sampling["sources"]


def test_the_recorded_key_names_the_alias_that_was_sampled():
    """`alias or "?"` is a fallback for an entry with no alias. Inverted, every
    source is keyed `"<name>.?"` and two sampled files in one source collide."""
    result = _result()

    _record_sampling(result, None, CONFIG)

    keys = list(result.metadata["sampling"]["sources"])
    assert keys == ["users.main"], keys
    assert "?" not in keys[0], f"the alias was replaced by its own fallback: {keys[0]}"


def test_nothing_is_recorded_when_nothing_was_sampled():
    """The other side of the early return: absent, not present-and-empty, so a
    consumer can use the key's presence as the signal."""
    unsampled = RootConfig.model_validate(
        {
            "sources": [
                {"name": "users", "files": [{"alias": "main", "path": "data.csv"}]}
            ],
            "validate": [
                {
                    "name": "t",
                    "dataset": "users",
                    "scope": "table",
                    "checks": ["row_count"],
                }
            ],
        }
    )
    result = _result()

    _record_sampling(result, None, unsampled)

    assert "sampling" not in result.metadata, result.metadata.get("sampling")
