"""A config produced by `heldtospec infer` has to be able to fail.

`tests/cli/test_infer.py` already asserts the generated config loads and defines
tasks. That is necessary and much weaker than it looks: a config whose every
threshold was `max: 999999` would load, define tasks, and never catch anything.
"Loadable" is not "useful", and an inferred quality gate that cannot fail is the
vacuity this audit keeps finding, handed to the user as a starting point.

So this asserts the property the feature exists for. A config inferred from a
dataset must

* pass on the data it was inferred from - otherwise the scaffold is unusable on
  arrival, and
* fail on the same data degraded - otherwise it is decoration.

All three strictness levels do both today. The levels also genuinely differ,
which is the second thing worth pinning: `strict` writes
`column_null_percentage: max 0.0`, `moderate` writes `max 1.0`, and `relaxed`
writes no null threshold at all, so 2% nulls fails the first two and passes the
third. A `--strictness` flag whose settings behaved identically would be a
different kind of vacuity.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
STRICTNESS = ["strict", "moderate", "relaxed"]
ROWS = 200


def _write(path, emails, amounts=None):
    import polars as pl

    pl.DataFrame(
        {
            "id": list(range(1, ROWS + 1)),
            "amount": amounts or [float(i % 50) + 1.0 for i in range(ROWS)],
            "email": emails,
        }
    ).write_parquet(path)
    return path


@pytest.fixture(scope="module")
def datasets(tmp_path_factory):
    base = tmp_path_factory.mktemp("infer")
    clean_emails = [f"user{i}@example.com" for i in range(ROWS)]
    return {
        "clean": _write(base / "clean.parquet", clean_emails),
        # 2% nulls: mild enough that a relaxed config is allowed to accept it.
        "mild": _write(base / "mild.parquet", clean_emails[:196] + [None] * 4),
        # Degraded in a way every level gates. Nulls alone would not do: a
        # `relaxed` config deliberately writes no null threshold, so 25% nulls
        # passing it is the documented behaviour, not a defect. My first version
        # of this fixture asserted otherwise and failed - the assumption was in
        # the test, not in the product. It also carries a value far outside the
        # learned range, which all three levels do gate.
        "degraded": _write(
            base / "degraded.parquet",
            clean_emails[:150] + [None] * 50,
            amounts=[float(i % 50) + 1.0 for i in range(ROWS - 1)] + [999999.0],
        ),
    }


def _run(*argv):
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", *argv],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


@pytest.fixture(scope="module")
def inferred(tmp_path_factory, datasets):
    """One config per strictness level, inferred from the clean dataset."""
    base = tmp_path_factory.mktemp("configs")
    configs = {}
    for level in STRICTNESS:
        target = base / f"{level}.yaml"
        exit_code, output = _run(
            "infer", str(datasets["clean"]), "--strictness", level, "-o", str(target)
        )
        assert exit_code == 0, output[-800:]
        assert target.exists()
        configs[level] = target
    return configs


def _against(config, dataset, tmp_path):
    """Repoint an inferred config at another dataset of the same shape."""
    text = config.read_text(encoding="utf-8")
    original = [
        line.split("path:", 1)[1].strip()
        for line in text.splitlines()
        if "path:" in line
    ][0]
    retargeted = tmp_path / f"{config.stem}_{dataset.stem}.yaml"
    retargeted.write_text(text.replace(original, str(dataset)), encoding="utf-8")
    return retargeted


@pytest.mark.parametrize("level", STRICTNESS)
def test_the_config_passes_on_the_data_it_learned_from(level, inferred, datasets):
    """A scaffold that fails on arrival is unusable."""
    exit_code, output = _run("-c", str(inferred[level]))
    assert exit_code == 0, output[-1200:]


@pytest.mark.parametrize("level", STRICTNESS)
def test_the_config_fails_on_clearly_degraded_data(level, inferred, datasets, tmp_path):
    """The property `test_the_inferred_config_is_loadable` cannot see: the gate
    must be able to close."""
    config = _against(inferred[level], datasets["degraded"], tmp_path)
    exit_code, _ = _run("-c", str(config))
    assert exit_code != 0, (
        f"a {level} config inferred from clean data accepted a value 20,000x "
        "outside the learned range"
    )


def test_strictness_is_ordered(inferred, datasets, tmp_path):
    """Anything `relaxed` rejects, `moderate` and `strict` must reject too.

    Without this the three levels could each be non-vacuous and still be
    incoherent - `relaxed` rejecting something `strict` accepts would make the
    flag meaningless in a different way.
    """
    verdicts = {}
    for level in STRICTNESS:
        config = _against(inferred[level], datasets["mild"], tmp_path)
        verdicts[level], _ = _run("-c", str(config))

    rejected = {level for level, code in verdicts.items() if code != 0}
    if "relaxed" in rejected:
        assert {"moderate", "strict"} <= rejected, verdicts
    if "moderate" in rejected:
        assert "strict" in rejected, verdicts


def test_the_levels_are_not_all_the_same(inferred, datasets, tmp_path):
    """A `--strictness` flag whose settings behave identically on every input is
    a flag that does nothing. 2% nulls is the case that separates them."""
    verdicts = {}
    for level in STRICTNESS:
        config = _against(inferred[level], datasets["mild"], tmp_path)
        verdicts[level], _ = _run("-c", str(config))

    assert len(set(verdicts.values())) > 1, (
        f"every strictness level gave the same verdict on 2% nulls: {verdicts}"
    )
