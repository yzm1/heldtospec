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
    """The same question `--validate-config` asks, asked the same way.

    This used to call `discover_and_load_all_metrics()` with no config and
    then `validate_config`, which is weaker than the CLI in two ways, and two
    fixtures filed as valid were rejected by it:

      * `valid_full_featured.yaml` declared `metric_packages:
        [metrics.basic_stats, metrics.completeness]`, neither importable --
        the modules are `heldtospec.metrics.*`. Passing the config to the loader
        is what attempts them, so the declaration was never tried here and
        the CLI exited 7, PLUGIN_ERROR.
      * `valid_column_metrics.yaml` used `row_count` in four column rules.
        It reads the whole slice: "requires slice input and cannot be used in
        a column-specific rule".

    `collect_config_issues` is the function behind both `--validate-config`
    and `heldtospec doctor -c`, so a fixture that passes here now passes there.
    """
    from heldtospec.cli.config_loader import load_configs_from_paths
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.validator import collect_config_issues

    config = load_configs_from_paths([FIXTURES / name])
    discover_and_load_all_metrics(current_config=config)

    issues = collect_config_issues(config)

    errors = [i for i in issues if i.severity == "error"]
    assert not errors, f"{name} is filed as valid but reports: {errors[0].message}"


@pytest.mark.parametrize("name", INVALID)
def test_invalid_fixtures_are_rejected(name):
    """Rejection may happen at load time or at validation time - either counts,
    but silence does not."""
    from heldtospec.cli.config_loader import load_configs_from_paths
    from heldtospec.errors import ConfigError
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.validator import validate_config

    discover_and_load_all_metrics()
    try:
        config = load_configs_from_paths([FIXTURES / "invalid" / name])
    except ConfigError:
        return  # rejected at load - correct

    result = validate_config(config)
    errors = [i for i in result.errors if i.severity == "error"]
    assert errors, f"{name} is filed as invalid but was accepted without complaint"
