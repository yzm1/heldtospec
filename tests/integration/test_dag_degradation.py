from concurrent.futures import ThreadPoolExecutor

import pytest

from heldtospec.config import DataSourceDefinition, FileSource, JoinRule
from heldtospec.config.models import DegradationPolicy
from heldtospec.dag import build_dataset
from heldtospec.errors import DataJoinError


def test_build_dataset_sequential_fail_strict(tmp_path):
    # Strict mode (default) -> should raise if any file misses
    bad_ds = DataSourceDefinition(
        name="bad",
        files=[FileSource(alias="A", path=str(tmp_path / "missing.csv"))],
    )
    with pytest.raises(Exception):  # Resilience wraps or re-raises original error
        build_dataset(
            bad_ds, degradation_policy=DegradationPolicy(continue_on_error=False)
        )


def test_build_dataset_sequential_fail_partial_but_base_missing(tmp_path):
    # Partial mode may preserve sibling work, but a dataset with no loaded
    # source is not a valid empty dataset and must remain observable.
    bad_ds = DataSourceDefinition(
        name="bad",
        files=[FileSource(alias="A", path=str(tmp_path / "missing.csv"))],
    )
    with pytest.raises(DataJoinError, match="All sources failed to load"):
        build_dataset(
            bad_ds, degradation_policy=DegradationPolicy(continue_on_error=True)
        )


def test_build_dataset_partial_skip_bad_join_file(tmp_path):
    # A exists, B missing. Join A+B. B should be skipped.
    fA = tmp_path / "A.csv"
    fA.write_text("id,val\n1,100")

    ds = DataSourceDefinition(
        name="partial_join",
        files=[
            FileSource(alias="A", path=str(fA)),
            FileSource(alias="B", path=str(tmp_path / "missing.csv")),
        ],
        join=[JoinRule(left="A.id", right="B.id", how="left")],
    )

    # Should log warning and return A (skipping join)
    lf = build_dataset(ds, degradation_policy=DegradationPolicy(continue_on_error=True))
    df = lf.collect()
    assert df.height == 1
    assert "val" in df.columns
    # B columns should NOT be present (since join skipped)
    # If B had columns, they won't appear.


def test_build_dataset_parallel_partial(tmp_path):
    # A, B, C. B missing. Parallel load.
    fA = tmp_path / "A.csv"
    fA.write_text("id,vA\n1,10")
    fC = tmp_path / "C.csv"  # Note: C is 3rd file
    fC.write_text("id,vC\n1,30")

    ds = DataSourceDefinition(
        name="parallel_partial",
        files=[
            FileSource(alias="A", path=str(fA)),
            FileSource(alias="B", path=str(tmp_path / "missing.csv")),
            FileSource(alias="C", path=str(fC)),
        ],
        # Join A+C. B is unused in join but listed.
        join=[JoinRule(left="A.id", right="C.id", how="left")],
    )

    with ThreadPoolExecutor(max_workers=3) as pool:
        lf = build_dataset(
            ds,
            executor=pool,
            degradation_policy=DegradationPolicy(continue_on_error=True),
        )

    df = lf.collect()
    assert df.height == 1
    assert "vA" in df.columns
    assert "vC" in df.columns
