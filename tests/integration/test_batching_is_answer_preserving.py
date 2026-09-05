"""`--no-batch-metrics` must change only the speed, never the answer.

Batching (vertical fusion) evaluates the ten `can_batch` metrics as one Polars
expression instead of one call each. It is an optimisation, and the whole
contract of an optimisation is that it is invisible in the result.

It was not. Finding 451: the batched path builds `MetricResult(value=val)`
straight from a Polars row, so the registry's `_reject_silent_nan` never saw it.
On a column mixing `+inf` and `-inf`, `column_mean`, `column_sum` and
`column_stddev` each returned a bare NaN when batched and a metric error when
not, and the same config exited 0 batched against 6 unbatched.

The unit test beside this one covers the NaN rule at the funnel. This covers the
invariant itself, end to end through the CLI in both modes, comparing every
value rather than only the exit code - a future divergence need not involve NaN
at all.

The two data files are chosen for the shapes that make an aggregate disagree
with itself: nulls, all-null, constants, mixed infinities, summation overflow,
signed zero, and the non-numeric dtypes where `pl.col(c).max()` will happily
answer where the metric's `__call__` declines.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Batchable metrics needing a parameter, and a value to give it. They cannot
#: sit in a bare `checks:` list, so they are configured under
#: `column_metrics`; excluding them instead would leave the fused expression
#: for a parameterised metric unexercised.
PARAMETERISED = {"column_percentile": {"p": 50}}


def _batchable() -> list[str]:
    """The metrics batching actually fuses, asked of the registry.

    This was a literal list of eight. `can_batch` declares ten, and the
    docstring above says ten -- so `column_percentile` and `row_count` were
    fused in production and compared by nothing. Deriving it means a metric
    that becomes batchable is covered the day the flag is set, which is the
    only moment anyone would think to update a list by hand.
    """
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metadata

    discover_and_load_all_metrics()
    found = []
    for name, metadata in get_all_metadata().items():
        module = (
            getattr(metadata.callable, "__module__", None)
            or type(metadata.callable).__module__
        )
        # Core only: an installed extension would make this depend on the
        # machine, for the reasons test_scaling_a_column_moves_the_right_
        # metrics.py records.
        if module.split(".", 1)[0] != "heldtospec":
            continue
        if getattr(metadata, "can_batch", False):
            found.append(name)
    return sorted(found)


BATCHABLE = _batchable()

#: Those that go straight into `checks:`.
BATCHABLE_CHECKS = [name for name in BATCHABLE if name not in PARAMETERISED]


def test_every_batchable_metric_is_exercised():
    """The guard that makes the derivation worth having."""
    exercised = set(BATCHABLE_CHECKS) | set(PARAMETERISED)

    assert exercised == set(BATCHABLE), sorted(set(BATCHABLE) - exercised)
    assert len(BATCHABLE) >= 10, BATCHABLE


def test_the_parameterised_entries_are_still_batchable_and_still_need_parameters():
    """If one stops needing a parameter it belongs in `checks:` with the rest,
    and if it stops being batchable it does not belong here at all."""
    from heldtospec.registry import get_all_metadata

    metadata = get_all_metadata()
    for name in PARAMETERISED:
        assert name in BATCHABLE, f"{name} is no longer batchable"
        required = {
            parameter
            for parameter, spec in (metadata[name].parameters or {}).items()
            if spec.get("required")
        }
        assert required, f"{name} no longer requires a parameter"
        assert required <= set(PARAMETERISED[name]), (
            f"{name} requires {sorted(required)} and PARAMETERISED supplies "
            f"{sorted(PARAMETERISED[name])}"
        )


@pytest.fixture
def awkward_numbers(tmp_path):
    import polars as pl

    infinity = float("inf")
    path = tmp_path / "numbers.parquet"
    pl.DataFrame(
        {
            "plain": [1.0, 2.0, 3.0, 4.0, 5.0],
            "withnull": [1.0, None, 3.0, None, 5.0],
            "allnull": [None, None, None, None, None],
            "constant": [7.0, 7.0, 7.0, 7.0, 7.0],
            "infs": [infinity, -infinity, 1.0, 2.0, 3.0],
            "dupes": [1.0, 1.0, 1.0, 2.0, 2.0],
            "overflow": [1e308, -1e308, 1.0, 0.0, -0.0],
        },
        strict=False,
    ).write_parquet(path)
    return path


@pytest.fixture
def mixed_dtypes(tmp_path):
    import datetime as dt

    import polars as pl

    path = tmp_path / "mixed.parquet"
    pl.DataFrame(
        {
            "text": ["alpha", "beta", "gamma", None, "beta"],
            "whole": [1, 2, 3, None, 5],
            "flag": [True, False, True, None, False],
            "day": [
                dt.date(2024, 1, 1),
                dt.date(2024, 6, 1),
                None,
                dt.date(2023, 1, 1),
                dt.date(2024, 1, 1),
            ],
            "moment": [
                dt.datetime(2024, 1, 1),
                None,
                dt.datetime(2024, 6, 1),
                dt.datetime(2023, 1, 1),
                dt.datetime(2024, 1, 1),
            ],
            "fraction": [1.5, 2.5, None, 4.5, 5.5],
        },
        strict=False,
    ).write_parquet(path)
    return path


def _parameterised_yaml() -> str:
    """`column_metrics` entries for the batchable metrics that take arguments.

    They go in a task of their own. Adding `column_metrics` to the task that
    carries `checks:` collapses that task's per-column expansion -- the run
    went from 40-odd records to 8 -- so sharing one task would have quietly
    thrown away most of what this file compares.
    """
    lines = []
    for name, parameters in sorted(PARAMETERISED.items()):
        lines.append(f"          - name: {name}")
        lines.append(f"            parameters: {json.dumps(parameters)}")
    return "\n".join(lines)


def _run(tmp_path, data, label, *flags):
    output = tmp_path / f"{label}.json"
    config = tmp_path / f"{label}.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {data}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [{", ".join(BATCHABLE_CHECKS)}]
  - name: parameterised
    dataset: s
    scope: each_column
    column_metrics:
      - cols: [".*"]
        metrics:
{_parameterised_yaml()}
outputs:
  - {{type: json, path: {output}}}
""",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert output.exists(), f"{label} wrote no output:\n{completed.stdout[-2000:]}"
    payload = json.loads(output.read_text(encoding="utf-8"))
    records = payload.get("results") or payload.get("records") or []
    assert records, f"{label} produced no records"
    return completed.returncode, {
        (str(r.get("column")), str(r.get("metric"))): (r.get("value"), r.get("error"))
        for r in records
    }


@pytest.mark.parametrize("dataset", ["awkward_numbers", "mixed_dtypes"])
def test_batching_changes_nothing_a_caller_can_observe(dataset, request, tmp_path):
    data = request.getfixturevalue(dataset)

    batched_code, batched = _run(tmp_path, data, "batched")
    plain_code, plain = _run(tmp_path, data, "plain", "--no-batch-metrics")

    assert batched_code == plain_code, (
        f"exit code depends on batching: {batched_code} batched, {plain_code} not. "
        "That is finding 451's signature."
    )
    assert set(batched) == set(plain), (
        f"only batched: {sorted(set(batched) - set(plain))}; "
        f"only unbatched: {sorted(set(plain) - set(batched))}"
    )
    differing = {
        key: (batched[key], plain[key])
        for key in sorted(set(batched) & set(plain))
        if batched[key] != plain[key]
    }
    assert not differing, f"batching changed {len(differing)} value(s): {differing}"


def test_the_comparison_would_notice_a_difference(awkward_numbers, tmp_path):
    """Guard on the guard: the two runs must actually produce values to compare.
    If both sides came back empty, or identical for a trivial reason, the test
    above would pass while checking nothing."""
    _, batched = _run(tmp_path, awkward_numbers, "sanity")
    assert len(batched) >= 40, len(batched)
    values = {value for value, _ in batched.values()}
    assert len(values) > 5, f"suspiciously uniform results: {values}"


class TestStreamingIsBoundedNotIdentical:
    """`--streaming` is a different contract from `--no-batch-metrics`.

    Batching must be invisible, and is. Streaming cannot be: it aggregates in
    chunks, so the summation order differs and the last bits differ with it. On
    an ordinary column of `[1, 1, 1, 2, 2]`, `column_stddev` answers

        streaming      0.5477225575051662
        non-streaming  0.5477225575051661

    and on a column holding `1e308` and `-1e308` the squared deviations overflow,
    where non-streaming reports `inf` and streaming reports an undefined result.
    Neither is wrong; they are different valid answers to arithmetic that has
    left the range of a float64.

    Asserting bit-equality here would be asserting something false, and forcing
    it would mean giving up chunked aggregation - the entire point of the flag.
    What can be promised is that the modes agree to within floating-point noise,
    and that each is deterministic with itself. That is what is pinned, so a
    change making streaming *materially* disagree is still caught.
    """

    def test_streaming_is_deterministic_with_itself(self, awkward_numbers, tmp_path):
        """The serious failure would be streaming disagreeing run to run - that
        would make every result unreproducible, not merely mode-dependent."""
        _, first = _run(tmp_path, awkward_numbers, "stream_a", "--streaming")
        _, second = _run(tmp_path, awkward_numbers, "stream_b", "--streaming")
        assert first == second

    def test_the_modes_agree_to_within_floating_point_noise(
        self, awkward_numbers, tmp_path
    ):
        import math

        _, streamed = _run(tmp_path, awkward_numbers, "stream_c", "--streaming")
        _, plain = _run(tmp_path, awkward_numbers, "plain_c")

        def as_finite_float(entry):
            value = entry[0]
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if math.isfinite(number) else None

        compared = 0
        for key in sorted(set(streamed) & set(plain)):
            left, right = as_finite_float(streamed[key]), as_finite_float(plain[key])
            if left is None or right is None:
                continue
            compared += 1
            assert math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-12), (
                f"{key} differs beyond floating-point noise: "
                f"streaming={left!r} plain={right!r}"
            )

        # Without this the loop above can skip everything and pass.
        assert compared >= 20, f"only {compared} finite values were comparable"
