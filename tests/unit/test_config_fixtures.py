"""The config fixtures under `tests/fixtures/configs/` must mean what they say.

That directory ships eleven YAML files plus a README describing them as valid
and invalid examples, and no test referenced any of them. So they drifted:
three of the five `valid_*.yaml` were not valid at all.

  valid_column_metrics.yaml   -> unknown metric 'column_std'   (it is column_stddev)
  valid_with_thresholds.yaml  -> unknown metric 'column_std'
  valid_full_featured.yaml    -> column "value1" not found; and cols [id, name,
                                 email] against a JSON file whose keys are
                                 id/name/category
  valid_with_joins.yaml       -> the same missing `email` column

Nothing noticed, because nothing looked. These tests make the directory's own
claim - "valid" loads and validates, "invalid" does not - into something that
fails when it stops being true.
"""

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent.parent / "fixtures" / "configs"

VALID = sorted(p.name for p in FIXTURES.glob("*.yaml"))
INVALID = sorted(p.name for p in (FIXTURES / "invalid").glob("*.yaml"))


def test_the_fixture_directory_is_where_this_test_thinks_it_is():
    """Guard against the globs above silently matching nothing."""
    assert VALID, f"no valid fixtures found under {FIXTURES}"
    assert INVALID, f"no invalid fixtures found under {FIXTURES / 'invalid'}"


@pytest.mark.parametrize("name", VALID)
def test_valid_fixtures_load_and_validate(name):
    from quivra.cli.config_loader import load_configs_from_paths
    from quivra.metric_loader import discover_and_load_all_metrics
    from quivra.validator import validate_config

    discover_and_load_all_metrics()
    config = load_configs_from_paths([FIXTURES / name])
    result = validate_config(config)

    errors = [i for i in result.errors if i.severity == "error"]
    assert not errors, f"{name} is filed as valid but reports: {errors[0].message}"


@pytest.mark.parametrize("name", INVALID)
def test_invalid_fixtures_are_rejected(name):
    """Rejection may happen at load time or at validation time - either counts,
    but silence does not."""
    from quivra.cli.config_loader import load_configs_from_paths
    from quivra.errors import ConfigError
    from quivra.metric_loader import discover_and_load_all_metrics
    from quivra.validator import validate_config

    discover_and_load_all_metrics()
    try:
        config = load_configs_from_paths([FIXTURES / "invalid" / name])
    except ConfigError:
        return  # rejected at load - correct

    result = validate_config(config)
    errors = [i for i in result.errors if i.severity == "error"]
    assert errors, f"{name} is filed as invalid but was accepted without complaint"
