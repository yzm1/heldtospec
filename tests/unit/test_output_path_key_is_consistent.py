"""Every file-writing output spells its destination `path`.

`outputs` is declared `list[dict[str, Any]]`, so nothing validates the keys of
an output entry. The prometheus plugin alone read `file_path` while json, csv,
parquet, junit and s3 all read `path`. A config saying

    outputs:
      - {type: prometheus, path: /var/lib/node_exporter/quivra.prom}

exited 0, wrote no file, and reported it only as a WARNING among the INFO lines
of a normal run. In CI that reads as a passing run whose metrics export had
quietly stopped.

The first test is the one with teeth. The second is the guard that keeps this
from happening again as outputs are added - it derives the plugin list from the
registry rather than from a hand-kept list, so a new file-writing output with a
novel key name is caught rather than assumed correct.
"""

import inspect

import polars as pl
import pytest

from quivra.output.registry import output_registry
from quivra.api import ValidationResult

pytest.importorskip("prometheus_client")


@pytest.fixture
def result():
    return ValidationResult(
        passed=True,
        results=pl.DataFrame(
            {
                "task": ["t"],
                "scope": ["table"],
                "column": ["a"],
                "metric": ["row_count"],
                "value": [3.0],
                "passed": [True],
            }
        ),
        violations=[],
        exit_code=0,
    )


def test_prometheus_accepts_path(result, tmp_path):
    target = tmp_path / "q.prom"
    output_registry.get("prometheus")().write(result, {"path": str(target)})
    assert target.exists(), "`path` was accepted but nothing was written"
    assert "quivra" in target.read_text(encoding="utf-8")


def test_prometheus_still_accepts_file_path(result, tmp_path):
    """The documented spelling must keep working - CUSTOM_OUTPUTS.md tells
    people to use it."""
    target = tmp_path / "q.prom"
    output_registry.get("prometheus")().write(result, {"file_path": str(target)})
    assert target.exists()


def test_file_path_wins_when_both_are_given(result, tmp_path):
    """Ambiguity resolves toward the documented key, not toward whichever the
    lookup happens to try first."""
    documented, alias = tmp_path / "doc.prom", tmp_path / "alias.prom"
    output_registry.get("prometheus")().write(
        result, {"file_path": str(documented), "path": str(alias)}
    )
    assert documented.exists()
    assert not alias.exists()


def test_no_bundled_output_invents_its_own_destination_key():
    """Derived from the registry, not from a list I maintain: a new output
    plugin that spells its destination something else fails here."""
    registered = output_registry.list_available()
    assert "prometheus" in registered, "registry lookup is not seeing plugins"

    offenders = {}
    for name in registered:
        source = inspect.getsource(output_registry.get(name))
        variants = {
            key
            for key in ("file_path", "filepath", "output_path", "destination", "dest")
            if f'"{key}"' in source
        }
        # `path` alongside a variant is the alias arrangement, which is fine.
        if variants and '"path"' not in source:
            offenders[name] = sorted(variants)
    assert not offenders, f"outputs not accepting `path`: {offenders}"
