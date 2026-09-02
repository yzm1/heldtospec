"""`--validate-config` must reject a metric whose arguments cannot be supplied.

`cardinality_ratio` compares a table against a parent, and the runtime only
supplies one when the task declares `references:`. Without that block the run
stops with "cannot call metric 'cardinality_ratio': missing a required
argument: 'references'" -- while `--validate-config` reported the config as
fine. `ex_join_validation.yaml`, a shipped example, carried exactly that fault
in three of its tasks.

The check already existed: `planning._validate_metric_binding` raises this
ConfigError during planning. `--validate-config` simply never reached the
planner, running `validate_analysis_task` and `validate_outputs` instead. So
this is the same shape as the unknown-scope, unknown-output-type and
invalid-scope-option gaps closed earlier in this audit: a rule the runtime
enforces that the validator did not.

`--plan` still exits 0 here. It is a third implementation of the same
question, `DryRunExecutor`, and reconciling the three is a larger change than
this one.
"""

import subprocess
import sys

import pytest

CONFIG = """version: "0.2"
sources:
  - name: orders
    files:
      - alias: orders
        path: {orders}
  - name: customers
    files:
      - alias: customers
        path: {customers}
validate:
  - name: t
    dataset: orders
    scope: table
{references}    checks:
      - name: cardinality_ratio
        parameters:
          column: customer_id
          parent: customers
          parent_column: customer_id
"""

WITH_REFERENCES = "    references:\n      customers: customers\n"


def _write(tmp_path, references: str):
    orders = tmp_path / "orders.csv"
    orders.write_text("order_id,customer_id\n10,1\n11,2\n")
    customers = tmp_path / "customers.csv"
    customers.write_text("customer_id\n1\n2\n")
    config = tmp_path / "c.yaml"
    config.write_text(
        CONFIG.format(orders=orders, customers=customers, references=references)
    )
    return config


def _run(config, *flags):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "--config", str(config), *flags],
        capture_output=True,
        text=True,
        timeout=300,
    )


@pytest.mark.parametrize("flag", ["--validate-config", None])
def test_a_metric_missing_its_references_is_rejected(tmp_path, flag):
    """Validation and the run must agree that this config cannot work."""
    config = _write(tmp_path, references="")

    result = _run(config) if flag is None else _run(config, flag)

    assert result.returncode == 1, result.stdout
    combined = result.stdout + result.stderr
    assert "cardinality_ratio" in combined
    assert "references" in combined


@pytest.mark.parametrize("flag", ["--validate-config", None])
def test_declaring_references_makes_it_valid(tmp_path, flag):
    """Guard: rejecting every use of the metric would pass the test above."""
    config = _write(tmp_path, references=WITH_REFERENCES)

    result = _run(config) if flag is None else _run(config, flag)

    assert result.returncode == 0, result.stdout + result.stderr


def test_validate_config_still_reads_no_data(tmp_path):
    """The planner runs with inspect_sources=False, so a missing file is fine.

    `--validate-config` promises to check everything that does not require
    reading source data. Wiring the planner in must not quietly break that.
    """
    config = _write(tmp_path, references=WITH_REFERENCES)
    (tmp_path / "orders.csv").unlink()
    (tmp_path / "customers.csv").unlink()

    assert _run(config, "--validate-config").returncode == 0
